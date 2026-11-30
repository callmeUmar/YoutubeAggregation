from typing import Any

import httplib2
import pytest
from googleapiclient.errors import HttpError

from backend.youtube.client import GoogleYouTubeApi
from backend.youtube.errors import (
    CommentsDisabled,
    QuotaExhausted,
    RateLimited,
    VideoNotFound,
    YouTubeApiError,
    YouTubeError,
    error_from_response,
)
from tests.fakes import FIXTURES


@pytest.mark.parametrize(
    ("fixture", "status", "expected"),
    [
        ("errors/comments_disabled.json", 403, CommentsDisabled),
        ("errors/quota_exceeded.json", 403, QuotaExhausted),
        ("errors/rate_limit_exceeded.json", 403, RateLimited),
        ("errors/video_not_found.json", 404, VideoNotFound),
        ("errors/server_error.json", 500, YouTubeApiError),
    ],
)
def test_error_bodies_map_to_typed_errors(fixture: str, status: int, expected: type[YouTubeError]) -> None:
    error = error_from_response(status, (FIXTURES / fixture).read_bytes())

    assert type(error) is expected
    assert error.status == status


def test_http_429_is_rate_limited_even_without_body() -> None:
    assert isinstance(error_from_response(429, b""), RateLimited)


def test_garbage_body_is_generic_api_error() -> None:
    assert isinstance(error_from_response(502, b"<html>bad gateway</html>"), YouTubeApiError)


class _RaisingRequest:
    def __init__(self, error: HttpError) -> None:
        self._error = error

    def execute(self) -> dict[str, Any]:
        raise self._error


def test_real_client_builds_offline_and_maps_http_errors() -> None:
    client = GoogleYouTubeApi("test-key")  # static discovery: no network (blocked in tests)
    body = (FIXTURES / "errors/comments_disabled.json").read_bytes()
    error = HttpError(httplib2.Response({"status": 403}), body)

    class _Resource:
        def list(self, **_params: Any) -> _RaisingRequest:
            return _RaisingRequest(error)

    client._service = type("Svc", (), {"commentThreads": lambda self: _Resource()})()

    with pytest.raises(CommentsDisabled):
        client.list("commentThreads", part="snippet", videoId="x")


def test_real_client_requires_api_key() -> None:
    with pytest.raises(ValueError):
        GoogleYouTubeApi("")
