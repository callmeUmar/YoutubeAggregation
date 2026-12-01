"""POST /analyses, GET /analyses/{key}, GET /analyses/{key}/comments, end to end.

YouTube is the fixture-backed fake (behind the real quota meter), the
sentiment model is the word-list fake, and jobs run inline.
"""

from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from backend.analysis.keywords import mentions
from backend.analysis.labels import Labeler
from backend.api.main import create_app
from backend.api.services import ServiceOverrides
from backend.config import Settings
from backend.db.models import Analysis, AnalysisComment, AnalysisStatus, Channel, Comment, Video
from backend.db.quota import record_units
from backend.jobs.pipeline import RESTART_MESSAGE
from tests.fake_labeler import FakeLabel, fake_labeler
from tests.fakes import CHANNEL_ID, FakeYouTubeApi

BODY = {
    "channel": "@examplechannel",
    "periodA": {"start": "2026-01-01", "end": "2026-01-31"},  # one video, comments disabled
    "periodB": {"start": "2026-02-01", "end": "2026-03-31"},  # two videos with comments
}
SOFT_LIMIT = 50


class Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.db_url = f"sqlite:///{tmp_path / 'api.db'}"
        self.api = FakeYouTubeApi()
        self.labeler = fake_labeler()
        self._clients: list[TestClient] = []

    def client(self, **settings: Any) -> TestClient:
        config = Settings(
            _env_file=None,
            database_url=self.db_url,
            youtube_api_key=settings.pop("youtube_api_key", "test-key"),
            quota_soft_limit=SOFT_LIMIT,
            **settings,
        )
        overrides = ServiceOverrides(
            raw_youtube_api=None if config.youtube_api_key == "" else (lambda: self.api),
            labeler=self.labeler,
            inline_jobs=True,
            keyword_min_mentions=1,
        )
        client = TestClient(create_app(config, overrides))
        client.__enter__()
        self._clients.append(client)
        return client

    @property
    def sessions(self) -> sessionmaker[Session]:
        factory: sessionmaker[Session] = self._clients[-1].app.state.session_factory  # type: ignore[attr-defined]
        return factory

    def exhaust_quota(self) -> None:
        with self.sessions() as s:
            record_units(s, SOFT_LIMIT)
            s.commit()

    def make_cache_stale(self) -> None:
        old = datetime.now(timezone.utc) - timedelta(days=3)
        with self.sessions() as s:
            s.execute(update(Channel).values(last_refreshed_at=old))
            s.execute(update(Video).values(comments_fetched_at=old))
            s.commit()

    def close(self) -> None:
        for client in self._clients:
            client.__exit__(None, None, None)


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.close()


def run(client: TestClient, body: dict[str, Any] = BODY) -> dict[str, Any]:
    started = client.post("/analyses", json=body)
    assert started.status_code in (200, 202), started.text
    job = client.get(f"/analyses/{started.json()['key']}").json()
    return job  # type: ignore[no-any-return]


def comments(client: TestClient, key: str, **params: Any) -> dict[str, Any]:
    response = client.get(f"/analyses/{key}/comments", params=params)
    assert response.status_code == 200, response.text
    return response.json()  # type: ignore[no-any-return]


def all_pages(client: TestClient, key: str, **params: Any) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = comments(client, key, **params, **({"cursor": cursor} if cursor else {}))
        items += page["items"]
        cursor = page["nextCursor"]
        if cursor is None:
            return items


# --------------------------------------------------------------------------- #
# Happy path
# --------------------------------------------------------------------------- #


def test_full_run_produces_a_validated_result(h: Harness) -> None:
    client = h.client()
    started = client.post("/analyses", json=BODY)

    assert started.status_code == 202
    assert started.json()["status"] == "queued" and len(started.json()["key"]) == 64

    job = client.get(f"/analyses/{started.json()['key']}").json()
    assert (job["status"], job["progress"], job["step"], job["error"]) == ("done", 100, "Done", None)
    result = job["result"]
    assert result["source"] == "youtube" and result["channel"]["handle"] == "@examplechannel"
    assert result["granularity"] == "week" and result["quotaLimited"] is False

    a, b = result["periods"]["A"], result["periods"]["B"]
    assert (a["videoCount"], a["videosSkipped"], a["commentCount"]) == (0, 1, 0)
    with h.sessions() as s:
        stored = s.scalar(select(func.count()).select_from(Comment)) or 0
    assert (b["videoCount"], b["videosSkipped"], b["commentCount"]) == (2, 0, stored)
    assert b["sentiment"]["praise"] == 3  # "Love the new format", "Best video… great editing", "Great tutorial"
    assert sum(t["commentCount"] for t in result["trend"] if t["period"] == "B") == b["commentCount"]
    assert [k["term"] for k in result["keywords"]["B"]][0] == "reply"  # 7 replies say "Reply n"
    assert result["keywords"]["A"] == []


def test_repeat_request_reuses_the_analysis_without_api_calls(h: Harness) -> None:
    client = h.client()
    first = run(client)
    calls = len(h.api.calls)

    for channel in ("@ExampleChannel", CHANNEL_ID, "https://www.youtube.com/@examplechannel"):
        again = client.post("/analyses", json={**BODY, "channel": channel})
        assert again.status_code == 200
        assert again.json()["key"] == first["key"] and again.json()["status"] == "done"
    assert len(h.api.calls) == calls


def test_labels_are_reused_across_analyses(h: Harness) -> None:
    client = h.client()
    run(client)
    labeler = h.labeler.label
    assert isinstance(labeler, FakeLabel)
    labeled = len(labeler.labeled)

    overlapping = {**BODY, "periodA": {"start": "2026-02-01", "end": "2026-02-28"},
                   "periodB": {"start": "2026-03-01", "end": "2026-03-31"}}
    assert run(client, overlapping)["status"] == "done"
    assert len(labeler.labeled) == labeled  # every comment already had a label for this model version


# --------------------------------------------------------------------------- #
# Evidence
# --------------------------------------------------------------------------- #


def test_every_keyword_count_equals_its_evidence_total(h: Harness) -> None:
    client = h.client()
    job = run(client)
    keywords = job["result"]["keywords"]["B"]
    assert keywords

    for keyword in keywords:
        listed = comments(client, job["key"], period="B", keyword=keyword["term"], limit=100)
        assert listed["total"] == keyword["count"], keyword["term"]
        for sentiment, count in keyword["sentiment"].items():
            narrowed = comments(client, job["key"], period="B", keyword=keyword["term"], sentiment=sentiment)
            assert narrowed["total"] == count
        assert all(mentions(item["text"], keyword["term"]) for item in listed["items"])


def test_sentiment_and_trend_bucket_totals_match_the_dashboard(h: Harness) -> None:
    client = h.client()
    job = run(client)
    result = job["result"]

    for sentiment, count in result["periods"]["B"]["sentiment"].items():
        assert comments(client, job["key"], period="B", sentiment=sentiment)["total"] == count
    for bucket in (t for t in result["trend"] if t["period"] == "B"):
        listed = comments(
            client, job["key"], period="B", videoPublishedFrom=bucket["start"], videoPublishedTo=bucket["end"]
        )
        assert listed["total"] == bucket["commentCount"]


@pytest.mark.parametrize("params", [{}, {"keyword": "reply"}])
def test_paging_covers_everything_once_in_order(h: Harness, params: dict[str, str]) -> None:
    client = h.client()
    job = run(client)

    paged = all_pages(client, job["key"], limit=2, **params)
    whole = comments(client, job["key"], limit=100, **params)

    assert [c["id"] for c in paged] == [c["id"] for c in whole["items"]]
    assert len(paged) == whole["total"] and len({c["id"] for c in paged}) == len(paged)
    order = [(-c["likeCount"], c["publishedAt"]) for c in paged]
    assert [o[0] for o in order] == sorted(o[0] for o in order)


def test_evidence_items_have_the_contract_shape(h: Harness) -> None:
    client = h.client()
    job = run(client)
    item = comments(client, job["key"], keyword="tutorial")["items"][0]

    assert item["text"] == "Great tutorial, thanks"
    assert item["authorName"] == "@viewer" and item["isReply"] is False and item["period"] == "B"
    assert item["video"]["url"] == "https://www.youtube.com/watch?v=vidMar2026a"
    assert item["url"] == f"https://www.youtube.com/watch?v=vidMar2026a&lc={item['id']}"


def test_evidence_errors(h: Harness) -> None:
    client = h.client()
    job = run(client)

    assert client.get("/analyses/nope/comments").json()["error"]["code"] == "NOT_FOUND"
    bad_cursor = client.get(f"/analyses/{job['key']}/comments", params={"cursor": "garbage"})
    assert (bad_cursor.status_code, bad_cursor.json()["error"]["code"]) == (422, "INVALID_REQUEST")
    bad_limit = client.get(f"/analyses/{job['key']}/comments", params={"limit": 101})
    assert bad_limit.json()["error"]["code"] == "INVALID_REQUEST"
    assert client.get("/analyses/nope").status_code == 404


# --------------------------------------------------------------------------- #
# Quota: a result from cache only when cached data exists (condition 2)
# --------------------------------------------------------------------------- #


def test_quota_exhausted_with_cached_data_gives_a_quota_limited_result(h: Harness) -> None:
    client = h.client(analysis_ttl_hours=0)  # every POST runs the analysis again
    fresh = run(client)
    h.make_cache_stale()  # the next run must call the API to refresh...
    h.exhaust_quota()  # ...but can't
    calls = len(h.api.calls)

    job = run(client)

    assert job["status"] == "done" and job["result"]["quotaLimited"] is True
    assert job["result"]["periods"] == fresh["result"]["periods"]  # same cached comments
    assert len(h.api.calls) == calls  # the meter refused every call


def test_quota_exhausted_for_an_unknown_channel_is_429_with_retry_at(h: Harness) -> None:
    client = h.client()
    h.exhaust_quota()

    response = client.post("/analyses", json=BODY)

    assert response.status_code == 429
    error = response.json()["error"]
    assert error["code"] == "QUOTA_EXHAUSTED" and error["retryAt"].endswith(("T07:00:00Z", "T08:00:00Z"))
    assert int(response.headers["Retry-After"]) > 0
    assert h.api.calls == []


def test_quota_exhausted_for_a_known_channel_without_cached_data_fails_the_job(h: Harness) -> None:
    client = h.client()
    client.post("/analyses", json={**BODY, "periodA": {"start": "2020-01-01", "end": "2020-01-02"},
                                   "periodB": {"start": "2020-01-03", "end": "2020-01-04"}})
    with h.sessions() as s:  # keep the channel (and its alias), drop all collected data
        s.execute(update(Channel).values(synced_from=None, last_refreshed_at=None))
        s.query(Video).delete()
        s.commit()
    h.exhaust_quota()

    job = run(client)

    assert job["status"] == "error"
    assert job["error"]["code"] == "QUOTA_EXHAUSTED" and job["error"]["retryAt"] is not None


# --------------------------------------------------------------------------- #
# Job errors and lifecycle
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("periods", "message"),
    [
        (
            {"periodA": {"start": "2024-01-01", "end": "2024-01-31"}, "periodB": {"start": "2024-02-01", "end": "2024-02-28"}},
            "No videos were published in these periods.",
        ),
        (
            {"periodA": {"start": "2026-01-01", "end": "2026-01-31"}, "periodB": {"start": "2025-01-01", "end": "2025-01-31"}},
            "Comments are turned off on every video in these periods.",
        ),
    ],
)
def test_nothing_to_analyze_is_comments_unavailable(h: Harness, periods: dict[str, Any], message: str) -> None:
    job = run(h.client(), {**BODY, **periods})
    assert job["status"] == "error"
    assert job["error"] == {"code": "COMMENTS_UNAVAILABLE", "message": message, "retryAt": None}


def test_a_failed_job_is_internal_and_runs_again_on_the_next_post(h: Harness) -> None:
    def broken(*_args: Any, **_kwargs: Any) -> Any:
        raise RuntimeError("model exploded")

    working = h.labeler
    h.labeler = Labeler(version=working.version, label=broken)
    failed = run(h.client())
    assert failed["status"] == "error"
    assert failed["error"]["code"] == "INTERNAL" and "exploded" not in failed["error"]["message"]

    h.labeler = working
    again = h.client().post("/analyses", json=BODY)
    assert again.status_code == 202
    assert h._clients[-1].get(f"/analyses/{again.json()['key']}").json()["status"] == "done"


def test_jobs_interrupted_by_a_restart_are_marked_failed(h: Harness) -> None:
    job = run(h.client())
    with h.sessions() as s:
        s.execute(update(Analysis).values(status=AnalysisStatus.running, result_json=None))
        s.commit()

    restarted = h.client()

    error = restarted.get(f"/analyses/{job['key']}").json()["error"]
    assert error == {"code": "INTERNAL", "message": RESTART_MESSAGE, "retryAt": None}
    with h.sessions() as s:
        assert s.scalar(select(func.count()).select_from(AnalysisComment)) > 0  # rows kept until a re-run


def test_missing_api_key_is_explained(h: Harness) -> None:
    response = h.client(youtube_api_key="").post("/analyses", json=BODY)
    assert response.status_code == 500
    assert response.json()["error"]["message"].startswith("YOUTUBE_API_KEY is not set")


def test_invalid_request_is_rejected_before_any_api_call(h: Harness) -> None:
    client = h.client()
    response = client.post("/analyses", json={**BODY, "groupBy": "commentPublishedAt"})
    assert response.json()["error"]["code"] == "INVALID_REQUEST"
    assert client.post("/analyses", json={**BODY, "channel": "https://www.youtube.com/c/Custom"}).status_code == 404
    assert h.api.calls == []



# --------------------------------------------------------------------------- #
# Step-4 additions
# --------------------------------------------------------------------------- #


def test_excluded_videos_get_their_own_key_and_are_not_fetched(h: Harness) -> None:
    client = h.client()
    everything = run(client)
    h.api.calls.clear()

    narrowed = run(client, {**BODY, "excludedVideoIds": ["vidMar2026a"]})

    assert narrowed["key"] != everything["key"]
    assert narrowed["result"]["periods"]["B"]["videoCount"] == everything["result"]["periods"]["B"]["videoCount"] - 1
    assert all(c["videoId"] != "vidMar2026a" for c in h.api.calls_to("commentThreads"))
    listed = comments(client, narrowed["key"], period="B", limit=100)["items"]
    assert listed and all(item["video"]["id"] != "vidMar2026a" for item in listed)
    same = client.post("/analyses", json={**BODY, "excludedVideoIds": ["vidMar2026a", "vidMar2026a"]})
    assert (same.status_code, same.json()["key"]) == (200, narrowed["key"])  # order and duplicates don't matter


def test_like_count_is_the_sum_of_comment_likes_per_period(h: Harness) -> None:
    client = h.client()
    job = run(client)
    for period in ("A", "B"):
        listed = comments(client, job["key"], period=period, limit=100)
        assert job["result"]["periods"][period]["likeCount"] == sum(item["likeCount"] for item in listed["items"])
    assert job["result"]["periods"]["B"]["likeCount"] > 0


def test_job_reports_phase_and_comments_found(h: Harness) -> None:
    seen: list[tuple[str | None, int | None]] = []
    working = h.labeler

    def spying_label(comments_: Any, **kwargs: Any) -> Any:
        with h.sessions() as s:  # what a poll would see while the mood is being read
            row = s.scalars(select(Analysis)).one()
            seen.append((row.phase, row.comments_found))
        return working.label(comments_, **kwargs)

    h.labeler = Labeler(version=working.version, label=spying_label)
    client = h.client()
    started = client.post("/analyses", json=BODY).json()
    job = client.get(f"/analyses/{started['key']}").json()

    assert (started["phase"], started["commentsFound"]) == (None, None)  # as queued
    total = sum(job["result"]["periods"][p]["commentCount"] for p in ("A", "B"))
    assert seen == [("mood", total)]
    assert (job["phase"], job["commentsFound"]) == ("keywords", total)


def test_a_result_saved_by_an_older_version_is_rerun(h: Harness) -> None:
    client = h.client()
    job = run(client)
    with h.sessions() as s:
        row = s.scalars(select(Analysis)).one()
        outdated = {**row.result_json}
        outdated["periods"] = {p: {k: v for k, v in summary.items() if k != "likeCount"} for p, summary in outdated["periods"].items()}
        row.result_json = outdated
        s.commit()

    shown = client.get(f"/analyses/{job['key']}").json()
    assert shown["status"] == "error" and "older version" in shown["error"]["message"]
    again = client.post("/analyses", json=BODY)
    assert again.status_code == 202
    assert client.get(f"/analyses/{job['key']}").json()["status"] == "done"
