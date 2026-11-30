from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Channel, Video
from backend.periods import Period
from backend.youtube.channels import resolve_channel
from backend.youtube.videos import sync_uploads, uploads_need_sync, videos_in_period
from tests.fakes import FakeYouTubeApi

NOW = datetime(2026, 4, 1, 12, tzinfo=timezone.utc)
JAN_1 = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def channel(db_session: Session, fake_api: FakeYouTubeApi) -> Channel:
    channel = resolve_channel(db_session, fake_api, "@examplechannel")
    fake_api.calls.clear()
    return channel


def test_paging_stops_once_videos_are_older_than_needed(
    db_session: Session, fake_api: FakeYouTubeApi, channel: Channel
) -> None:
    stored = sync_uploads(db_session, fake_api, channel, since=JAN_1, now=NOW)

    pages = [p.get("pageToken") for p in fake_api.calls_to("playlistItems")]
    assert pages == [None, "PAGE2"]  # page 2 reaches Dec 2025 < Jan 1 -> PAGE3 never requested
    assert all(p["maxResults"] == 50 for p in fake_api.calls_to("playlistItems"))
    # Only in-range videos get details; the private item without a date is skipped.
    assert [p["id"] for p in fake_api.calls_to("videos")] == ["vidMar2026a,vidFeb2026a,vidJan2026a"]
    assert stored == 3


def test_synced_videos_store_publish_date_and_comment_count(
    db_session: Session, fake_api: FakeYouTubeApi, channel: Channel
) -> None:
    sync_uploads(db_session, fake_api, channel, since=JAN_1, now=NOW)

    feb = db_session.get(Video, "vidFeb2026a")
    jan = db_session.get(Video, "vidJan2026a")
    assert feb is not None and jan is not None
    assert feb.published_at == datetime(2026, 2, 15, 15, tzinfo=timezone.utc)
    assert feb.comment_count == 130
    assert jan.comment_count is None  # statistics.commentCount absent
    assert channel.last_refreshed_at == NOW
    assert channel.synced_from == JAN_1


def test_full_pagination_follows_every_next_page_token(
    db_session: Session, fake_api: FakeYouTubeApi, channel: Channel
) -> None:
    sync_uploads(db_session, fake_api, channel, since=datetime(2025, 1, 1, tzinfo=timezone.utc), now=NOW)

    assert [p.get("pageToken") for p in fake_api.calls_to("playlistItems")] == [None, "PAGE2", "PAGE3"]
    assert len(db_session.scalars(select(Video)).all()) == 6


def test_videos_in_period_is_newest_first_and_reports_cap(
    db_session: Session, fake_api: FakeYouTubeApi, channel: Channel
) -> None:
    sync_uploads(db_session, fake_api, channel, since=JAN_1, now=NOW)
    feb_to_mar = Period(start=date(2026, 2, 1), end=date(2026, 3, 31))

    videos, cap_hit = videos_in_period(db_session, channel.id, feb_to_mar, cap=1)
    assert [v.id for v in videos] == ["vidMar2026a"] and cap_hit

    videos, cap_hit = videos_in_period(db_session, channel.id, feb_to_mar, cap=50)
    assert [v.id for v in videos] == ["vidMar2026a", "vidFeb2026a"] and not cap_hit


def test_period_end_date_is_inclusive(db_session: Session, fake_api: FakeYouTubeApi, channel: Channel) -> None:
    sync_uploads(db_session, fake_api, channel, since=JAN_1, now=NOW)
    only_feb_15 = Period(start=date(2026, 2, 15), end=date(2026, 2, 15))

    videos, _ = videos_in_period(db_session, channel.id, only_feb_15, cap=50)
    assert [v.id for v in videos] == ["vidFeb2026a"]


def test_uploads_need_sync_rules(db_session: Session, channel: Channel) -> None:
    assert uploads_need_sync(channel, JAN_1, NOW, 24)  # never synced

    channel.synced_from, channel.last_refreshed_at = JAN_1, NOW
    assert not uploads_need_sync(channel, JAN_1, NOW + timedelta(hours=23), 24)  # fresh, covered
    assert uploads_need_sync(channel, JAN_1, NOW + timedelta(hours=24), 24)  # stale
    assert uploads_need_sync(channel, JAN_1 - timedelta(days=1), NOW, 24)  # needs older videos
