from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.config import Settings
from backend.db.models import Channel, Comment
from backend.db.quota import units_used_today
from backend.periods import Period
from backend.youtube.channels import resolve_channel
from backend.youtube.collector import CollectionReport, collect
from backend.youtube.metered import MeteredYouTubeApi
from tests.fakes import FakeYouTubeApi

NOW = datetime(2026, 4, 1, 12, tzinfo=timezone.utc)
PERIODS = {
    "A": Period(start=date(2026, 1, 1), end=date(2026, 1, 31)),
    "B": Period(start=date(2026, 2, 1), end=date(2026, 3, 31)),
}


@pytest.fixture
def settings() -> Settings:
    return Settings(_env_file=None, database_url="sqlite://")


@pytest.fixture
def channel(db_session: Session, fake_api: FakeYouTubeApi) -> Channel:
    channel = resolve_channel(db_session, fake_api, "@examplechannel")
    fake_api.calls.clear()
    return channel


def run(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
    now: datetime = NOW,
    periods: dict[str, Period] = PERIODS,
    soft_limit: int = 8000,
) -> CollectionReport:
    api = MeteredYouTubeApi(fake_api, session_factory, soft_limit=soft_limit)
    return collect(db_session, api, channel, periods, settings, now=now)


def comment_count(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(Comment)) or 0


def test_full_collection_report(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    report = run(db_session, session_factory, fake_api, channel, settings)

    assert report.periods["A"].video_ids == ["vidJan2026a"]
    assert report.periods["B"].video_ids == ["vidMar2026a", "vidFeb2026a"]
    assert not report.periods["A"].cap_hit and not report.periods["B"].cap_hit
    assert [(s.video_id, s.reason) for s in report.skipped_videos] == [("vidJan2026a", "comments_disabled")]
    assert report.threads_cap_hit == [] and not report.quota_exhausted
    assert report.api_units_used == len(fake_api.calls)
    assert comment_count(db_session) == 1 + 3 + 9  # Mar thread + Feb threads + Feb replies
    with session_factory() as s:
        assert units_used_today(s, now=datetime.now(timezone.utc)) == report.api_units_used


def test_repeat_within_24h_is_served_from_cache(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    first = run(db_session, session_factory, fake_api, channel, settings)
    fake_api.calls.clear()

    second = run(db_session, session_factory, fake_api, channel, settings, now=NOW + timedelta(hours=23))

    assert fake_api.calls == []
    assert second.api_units_used == 0
    assert second.periods == first.periods
    assert second.skipped_videos == first.skipped_videos


def test_repeat_after_24h_refreshes_incrementally(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    run(db_session, session_factory, fake_api, channel, settings)
    fake_api.calls.clear()
    fake_api.threads[("vidFeb2026a", None)] = "comment_threads/vidFeb2026a_new.json"

    run(db_session, session_factory, fake_api, channel, settings, now=NOW + timedelta(hours=25))

    assert len(fake_api.calls_to("playlistItems")) >= 1  # uploads re-listed
    feb_pages = [c.get("pageToken") for c in fake_api.calls_to("commentThreads") if c["videoId"] == "vidFeb2026a"]
    assert feb_pages == [None]  # stopped at first known thread
    assert fake_api.calls_to("comments") == []
    assert db_session.get(Comment, "UgxFeb4") is not None


def test_older_range_within_24h_still_syncs_uploads(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    run(db_session, session_factory, fake_api, channel, settings)
    fake_api.calls.clear()
    older = {"A": Period(start=date(2025, 11, 1), end=date(2025, 11, 30)), "B": PERIODS["B"]}
    fake_api.threads[("vidNov2025a", None)] = "comment_threads/empty.json"  # no comments yet

    report = run(db_session, session_factory, fake_api, channel, settings, now=NOW + timedelta(hours=1), periods=older)

    assert len(fake_api.calls_to("playlistItems")) >= 2
    assert report.periods["A"].video_ids == ["vidNov2025a"]


def test_quota_soft_limit_keeps_fetched_data_and_flags_report(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    # 3 calls to list uploads, 1 for Jan (disabled), 1 for Mar -> limit hit before Feb.
    report = run(db_session, session_factory, fake_api, channel, settings, soft_limit=5)

    assert report.quota_exhausted
    assert report.api_units_used == 5
    assert db_session.get(Comment, "UgxMar1") is not None  # fetched before the limit: kept
    assert db_session.get(Comment, "UgxFeb1") is None
    assert report.periods["B"].video_ids == ["vidMar2026a", "vidFeb2026a"]  # selection still from cache


def test_video_cap_is_reported(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    capped = settings.model_copy(update={"max_videos_per_period": 1, "max_threads_per_video": 1})

    report = run(db_session, session_factory, fake_api, channel, capped)

    assert report.periods["B"].cap_hit and report.periods["B"].video_ids == ["vidMar2026a"]
    assert not report.periods["A"].cap_hit
    assert report.threads_cap_hit == []  # Mar has exactly 1 thread and no next page


def test_progress_callback_reports_steps(
    db_session: Session,
    session_factory: sessionmaker[Session],
    fake_api: FakeYouTubeApi,
    channel: Channel,
    settings: Settings,
) -> None:
    seen: list[tuple[str, int, int]] = []
    api = MeteredYouTubeApi(fake_api, session_factory, soft_limit=8000)

    collect(db_session, api, channel, PERIODS, settings, on_progress=lambda *a: seen.append(a), now=NOW)

    assert seen[0] == ("listing_videos", 0, 1)
    assert seen[-1] == ("fetching_comments", 3, 3)
