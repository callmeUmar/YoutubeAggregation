"""Error-code mapping (internal -> wire) and the error envelope over HTTP."""

from collections.abc import Iterator
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.errors import (
    DEFAULT_MESSAGES,
    HTTP_STATUS,
    JOB_ERRORS,
    ApiError,
    job_error_body,
)
from backend.api.main import create_app
from backend.api.schemas import AnalysisRequest, ApiErrorCode
from backend.config import Settings
from backend.db.models import ErrorCode
from backend.db.quota import next_quota_reset
from backend.youtube.errors import ChannelNotFound, QuotaExhausted, RateLimited, YouTubeApiError

UTC = timezone.utc
ORIGIN = "http://localhost:5173"


# --------------------------------------------------------------------------- #
# Mapping tables
# --------------------------------------------------------------------------- #


def test_every_internal_error_code_has_a_wire_code() -> None:
    assert set(JOB_ERRORS) == set(ErrorCode)


def test_every_wire_code_has_a_status_and_a_message() -> None:
    assert set(HTTP_STATUS) == set(ApiErrorCode)
    assert set(DEFAULT_MESSAGES) == set(ApiErrorCode)


@pytest.mark.parametrize(
    ("internal", "wire"),
    [
        (ErrorCode.channel_not_found, ApiErrorCode.INVALID_CHANNEL),
        (ErrorCode.no_videos_in_range, ApiErrorCode.COMMENTS_UNAVAILABLE),
        (ErrorCode.comments_disabled_all, ApiErrorCode.COMMENTS_UNAVAILABLE),
        (ErrorCode.quota_exhausted, ApiErrorCode.QUOTA_EXHAUSTED),
        (ErrorCode.rate_limited, ApiErrorCode.RATE_LIMITED),
        (ErrorCode.internal, ApiErrorCode.INTERNAL),
    ],
)
def test_job_error_mapping(internal: ErrorCode, wire: ApiErrorCode) -> None:
    body = job_error_body(internal)
    assert body.code is wire
    assert body.message  # never empty, even without a stored error_message


def test_job_error_keeps_the_stored_message() -> None:
    assert job_error_body(ErrorCode.internal, "disk full").message == "disk full"


def test_quota_errors_carry_the_next_pacific_midnight() -> None:
    now = datetime(2026, 11, 11, 20, tzinfo=UTC)  # 12:00 PST
    body = job_error_body(ErrorCode.quota_exhausted, now=now)
    assert body.retry_at == datetime(2026, 11, 12, 8, tzinfo=UTC)
    assert job_error_body(ErrorCode.rate_limited, now=now).retry_at is None


@pytest.mark.parametrize(
    ("now", "reset"),
    [
        (datetime(2026, 7, 1, 12, tzinfo=UTC), datetime(2026, 7, 2, 7, tzinfo=UTC)),  # PDT
        (datetime(2026, 11, 30, 9, tzinfo=UTC), datetime(2026, 12, 1, 8, tzinfo=UTC)),  # PST
        (datetime(2026, 11, 30, 7, 59, tzinfo=UTC), datetime(2026, 11, 30, 8, tzinfo=UTC)),  # 23:59 PST
        (datetime(2026, 10, 31, 20, tzinfo=UTC), datetime(2026, 11, 1, 7, tzinfo=UTC)),  # day DST ends
        (datetime(2026, 11, 1, 12, tzinfo=UTC), datetime(2026, 11, 2, 8, tzinfo=UTC)),
    ],
)
def test_next_quota_reset(now: datetime, reset: datetime) -> None:
    assert next_quota_reset(now) == reset


@pytest.mark.parametrize(
    ("exc", "code", "status"),
    [
        (ChannelNotFound("Not a channel ID: '/c/foo'"), ApiErrorCode.INVALID_CHANNEL, 404),
        (QuotaExhausted("quota"), ApiErrorCode.QUOTA_EXHAUSTED, 429),
        (RateLimited("slow down"), ApiErrorCode.RATE_LIMITED, 429),
        (YouTubeApiError("Backend Error", status=503, reason="backendError"), ApiErrorCode.INTERNAL, 500),
    ],
)
def test_youtube_errors_map_to_wire_codes(exc: Exception, code: ApiErrorCode, status: int) -> None:
    error = ApiError.from_youtube(exc)  # type: ignore[arg-type]
    assert (error.body.code, error.status_code) == (code, status)


def test_channel_not_found_explains_the_input_but_upstream_errors_do_not_leak() -> None:
    assert "/c/foo" in ApiError.from_youtube(ChannelNotFound("Not a channel ID: '/c/foo'")).body.message
    internal = ApiError.from_youtube(YouTubeApiError("Backend Error at 10.0.0.7", status=503))
    assert internal.body.message == DEFAULT_MESSAGES[ApiErrorCode.INTERNAL]


# --------------------------------------------------------------------------- #
# Over HTTP
# --------------------------------------------------------------------------- #


@pytest.fixture
def error_client(settings: Settings) -> Iterator[TestClient]:
    app: FastAPI = create_app(settings)

    @app.get("/_test/api-error")
    def _api_error() -> None:
        raise ApiError(ApiErrorCode.QUOTA_EXHAUSTED)

    @app.post("/_test/validate")
    def _validate(body: AnalysisRequest) -> dict[str, str]:
        return {"channel": body.channel}

    @app.get("/_test/boom")
    def _boom() -> None:
        raise RuntimeError("secret internals")

    with TestClient(app, raise_server_exceptions=False) as client:
        yield client


def test_api_error_uses_envelope_status_and_retry_after(error_client: TestClient) -> None:
    response = error_client.get("/_test/api-error")

    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "QUOTA_EXHAUSTED"
    assert error["retryAt"].endswith(("T07:00:00Z", "T08:00:00Z"))  # midnight Pacific
    assert 0 < int(response.headers["Retry-After"]) <= 25 * 3600


def test_validation_error_becomes_invalid_request(error_client: TestClient) -> None:
    body = {
        "channel": "@x",
        "periodA": {"start": "2026-02-01", "end": "2026-01-01"},
        "periodB": {"start": "2026-03-01", "end": "2026-03-02"},
    }
    response = error_client.post("/_test/validate", json=body)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "INVALID_REQUEST"
    assert "periodA" in error["message"] and "start must be on or before end" in error["message"]
    assert "detail" not in response.json()


def test_unknown_route_is_not_found(error_client: TestClient) -> None:
    response = error_client.get("/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "NOT_FOUND"


def test_wrong_method_keeps_its_status_and_allow_header(error_client: TestClient) -> None:
    response = error_client.post("/health")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert "GET" in response.headers["Allow"]


def test_unexpected_exception_is_internal_and_keeps_cors_headers(
    error_client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    response = error_client.get("/_test/boom", headers={"Origin": ORIGIN})

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "INTERNAL", "message": DEFAULT_MESSAGES[ApiErrorCode.INTERNAL], "retryAt": None}
    }
    assert "secret internals" not in response.text
    # Without this header the browser hides the response and the UI reports a network failure.
    assert response.headers["access-control-allow-origin"] == ORIGIN
    assert "secret internals" in caplog.text  # logged server-side


def test_health_still_works(error_client: TestClient) -> None:
    assert error_client.get("/health").json() == {"ok": True, "quotaUsedToday": 0}
