"""The API contract models: request validation, response invariants, the shared
example payloads in fixtures/contract/, and drift checks against the frontend's
TypeScript copy of the contract."""

import json
import re
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import BaseModel, TypeAdapter, ValidationError

from backend.api import schemas
from backend.api.schemas import (
    AnalysisJob,
    AnalysisRequest,
    AnalysisResult,
    ApiErrorCode,
    CommentPage,
    ErrorResponse,
    VideoQuery,
    VideoSummary,
    channel_info,
)

ROOT = Path(__file__).resolve().parents[1]
CONTRACT_FIXTURES = ROOT / "fixtures" / "contract"
FRONTEND_API = ROOT / "frontend" / "src" / "api"
NOW = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _fixed_now(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schemas, "utcnow", lambda: NOW)


def _request(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "channel": "@creatorlab",
        "periodA": {"start": "2026-05-16", "end": "2026-08-13"},
        "periodB": {"start": "2026-08-14", "end": "2026-11-11"},
        "groupBy": "videoPublishedAt",
    }
    body.update(overrides)
    return body


def _fixture(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((CONTRACT_FIXTURES / name).read_text())
    return data


def _wire(model: BaseModel) -> Any:
    return model.model_dump(mode="json", by_alias=True)


# --------------------------------------------------------------------------- #
# Request
# --------------------------------------------------------------------------- #


def test_request_accepts_the_frontend_payload() -> None:
    request = AnalysisRequest.model_validate(_request(channel="  @creatorlab "))

    assert request.channel == "@creatorlab"
    assert request.period_a.to_period().start == date(2026, 5, 16)
    assert request.period_b.days == 90
    assert _wire(request)["periodA"] == {"start": "2026-05-16", "end": "2026-08-13"}


def test_group_by_defaults_to_video_published_at() -> None:
    body = _request()
    del body["groupBy"]
    assert AnalysisRequest.model_validate(body).group_by == "videoPublishedAt"


def test_end_date_one_day_ahead_of_utc_is_allowed() -> None:
    """A viewer at UTC+14 can pick 'today' when it is already tomorrow there."""
    AnalysisRequest.model_validate(_request(periodB={"start": "2026-11-01", "end": "2026-12-01"}))


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"periodA": {"start": "2026-08-13", "end": "2026-05-16"}}, "start must be on or before end"),
        ({"periodA": {"start": "2025-01-01", "end": "2026-01-02"}}, "periodA is longer than 366 days"),
        ({"periodB": {"start": "2026-08-13", "end": "2026-09-01"}}, "periodA and periodB overlap"),
        ({"periodA": {"start": "2005-04-22", "end": "2005-05-01"}}, "periodA starts before YouTube launched"),
        ({"periodB": {"start": "2026-11-01", "end": "2026-12-02"}}, "periodB ends in the future"),
        ({"periodA": {"start": "2026-02-30", "end": "2026-03-01"}}, "valid date"),
        ({"groupBy": "commentPublishedAt"}, "videoPublishedAt"),
        ({"channel": "   "}, "at least 1 character"),
    ],
)
def test_request_rejects_invalid_input(overrides: dict[str, Any], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        AnalysisRequest.model_validate(_request(**overrides))


def test_period_of_exactly_366_days_is_allowed() -> None:
    AnalysisRequest.model_validate(_request(periodA={"start": "2025-01-01", "end": "2026-01-01"}))


# --------------------------------------------------------------------------- #
# Responses: example payloads and invariants
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("name", "model"),
    [
        ("analysis_job_done.json", AnalysisJob),
        ("comment_page.json", CommentPage),
        ("videos.json", list[VideoSummary]),
        ("error_quota.json", ErrorResponse),
    ],
)
def test_example_payloads_round_trip_exactly(name: str, model: Any) -> None:
    payload: Any = json.loads((CONTRACT_FIXTURES / name).read_text())
    adapter = TypeAdapter(model)
    assert adapter.dump_python(adapter.validate_python(payload), mode="json", by_alias=True) == payload


def test_timestamps_serialize_as_utc_with_z() -> None:
    job = AnalysisJob.model_validate(_fixture("analysis_job_done.json"))
    assert _wire(job)["result"]["generatedAt"] == "2026-11-11T18:00:00Z"


# A running job's progress object at the start of the mood phase.
PROGRESS: dict[str, Any] = {
    "phase": "mood",
    "videosDone": 12,
    "videosTotal": 12,
    "commentsFound": 5972,
    "commentsLabeled": 0,
    "commentsToLabel": 4100,
    "updatedAt": "2026-11-11T18:00:00Z",
}

def _result() -> dict[str, Any]:
    result: dict[str, Any] = _fixture("analysis_job_done.json")["result"]
    return result


def test_comment_count_must_equal_the_sentiment_total() -> None:
    result = _result()
    result["periods"]["A"]["commentCount"] += 1
    with pytest.raises(ValidationError, match="commentCount"):
        AnalysisResult.model_validate(result)


def test_keyword_count_must_equal_its_sentiment_total() -> None:
    result = _result()
    result["keywords"]["B"][0]["count"] = 999
    with pytest.raises(ValidationError, match="count"):
        AnalysisResult.model_validate(result)


def test_result_needs_both_periods() -> None:
    result = _result()
    del result["periods"]["B"]
    with pytest.raises(ValidationError, match="exactly the keys A and B"):
        AnalysisResult.model_validate(result)


def test_period_label_must_match_its_key() -> None:
    result = _result()
    result["periods"]["B"]["period"] = "A"
    with pytest.raises(ValidationError, match="periods.B.period"):
        AnalysisResult.model_validate(result)


@pytest.mark.parametrize(
    ("status", "error", "with_result", "message"),
    [
        ("done", None, False, "result must be set"),
        ("running", None, True, "result must be set"),
        ("error", None, False, "error must be set"),
        ("queued", {"code": "INTERNAL", "message": "x"}, False, "error must be set"),
    ],
)
def test_job_status_must_match_result_and_error(
    status: str, error: dict[str, str] | None, with_result: bool, message: str
) -> None:
    job = {"key": "k", "status": status, "step": None, "progress": None, "error": error}
    job["result"] = _result() if with_result else None
    with pytest.raises(ValidationError, match=message):
        AnalysisJob.model_validate(job)


def test_failed_job_carries_the_error_envelope() -> None:
    job = AnalysisJob.model_validate(
        {
            "key": "k",
            "status": "error",
            "step": "Fetching comments",
            "progress": {**PROGRESS, "phase": "comments", "videosDone": 3, "videosTotal": 12, "commentsFound": 1200},
            "error": {"code": "COMMENTS_UNAVAILABLE", "message": "No videos were published in these periods."},
        }
    )
    assert _wire(job)["error"] == {
        "code": "COMMENTS_UNAVAILABLE",
        "message": "No videos were published in these periods.",
        "retryAt": None,
    }


def test_channel_info_adds_at_sign_and_builds_url() -> None:
    assert _wire(channel_info("UCx", "creatorlab", "Creator Lab")) == {
        "id": "UCx",
        "handle": "@creatorlab",
        "title": "Creator Lab",
        "url": "https://www.youtube.com/@creatorlab",
    }
    assert channel_info("UCx", None, "T").url == "https://www.youtube.com/channel/UCx"


# --------------------------------------------------------------------------- #
# Drift checks against frontend/src/api/*.ts
# --------------------------------------------------------------------------- #


def _ts_const_list(file: str, name: str) -> list[str]:
    source = (FRONTEND_API / file).read_text()
    match = re.search(rf"export const {name} = \[(.*?)\] as const;", source, re.DOTALL)
    assert match, f"{name} not found in {file}"
    return re.findall(r"'([^']+)'", match.group(1))


def test_frontend_sentiments_periods_and_phases_match() -> None:
    assert _ts_const_list("types.ts", "SENTIMENTS") == list(get_args(schemas.Sentiment))
    assert _ts_const_list("types.ts", "PERIOD_IDS") == list(get_args(schemas.PeriodId))
    assert _ts_const_list("types.ts", "PHASES") == list(get_args(schemas.Phase))


def test_frontend_knows_every_wire_error_code() -> None:
    assert _ts_const_list("errors.ts", "API_ERROR_CODES") == [code.value for code in ApiErrorCode]


# --------------------------------------------------------------------------- #
# Step-4 additions: excludedVideoIds, GET /videos query, likeCount, phase
# --------------------------------------------------------------------------- #


def test_excluded_video_ids_are_sorted_and_deduplicated() -> None:
    request = AnalysisRequest.model_validate(_request(excludedVideoIds=["v3", "v1", "v3", " v2 "]))
    assert request.excluded_video_ids == ["v1", "v2", "v3"]
    assert AnalysisRequest.model_validate(_request()).excluded_video_ids == []


def test_too_many_excluded_videos_are_rejected() -> None:
    with pytest.raises(ValidationError, match="at most 100"):
        AnalysisRequest.model_validate(_request(excludedVideoIds=[f"v{i}" for i in range(101)]))


def test_video_query_uses_the_same_period_rules() -> None:
    query = VideoQuery.model_validate(
        {"channel": "@x", "aStart": "2026-05-16", "aEnd": "2026-08-13", "bStart": "2026-08-14", "bEnd": "2026-11-11"}
    )
    assert query.period_a.days == 90 and query.period_b.start == date(2026, 8, 14)
    with pytest.raises(ValidationError, match="periodA and periodB overlap"):
        VideoQuery.model_validate(
            {"channel": "@x", "aStart": "2026-05-16", "aEnd": "2026-09-01", "bStart": "2026-08-14", "bEnd": "2026-11-11"}
        )


def test_like_count_and_the_progress_object_are_required_on_the_wire() -> None:
    result = _result()
    del result["periods"]["A"]["likeCount"]
    with pytest.raises(ValidationError, match="likeCount"):
        AnalysisResult.model_validate(result)
    running = {"key": "k", "status": "running", "step": None}
    with pytest.raises(ValidationError, match="progress"):
        AnalysisJob.model_validate(running)  # null is allowed (queued), missing is not
    with pytest.raises(ValidationError, match="phase"):
        AnalysisJob.model_validate({**running, "progress": {**PROGRESS, "phase": "bogus"}})
    with pytest.raises(ValidationError, match="updatedAt"):
        AnalysisJob.model_validate({**running, "progress": {k: v for k, v in PROGRESS.items() if k != "updatedAt"}})
    with pytest.raises(ValidationError, match="commentsLabeled"):
        AnalysisJob.model_validate({**running, "progress": {**PROGRESS, "commentsLabeled": -1}})
