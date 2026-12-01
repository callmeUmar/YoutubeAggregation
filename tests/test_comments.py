from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Comment, Video
from backend.youtube.channels import resolve_channel
from backend.youtube.comments import sync_video_comments
from backend.youtube.errors import YouTubeApiError
from backend.youtube.videos import sync_uploads
from tests.fakes import FakeYouTubeApi

NOW = datetime(2026, 4, 1, 12, tzinfo=timezone.utc)


@pytest.fixture
def videos(db_session: Session, fake_api: FakeYouTubeApi) -> dict[str, Video]:
    channel = resolve_channel(db_session, fake_api, "@examplechannel")
    sync_uploads(db_session, fake_api, channel, since=datetime(2026, 1, 1, tzinfo=timezone.utc), now=NOW)
    fake_api.calls.clear()
    return {v.id: v for v in db_session.scalars(select(Video))}


def stored(session: Session, video_id: str) -> dict[str, str | None]:
    """comment id -> parent id for one video."""
    rows = session.execute(select(Comment.id, Comment.parent_id).where(Comment.video_id == video_id))
    return {cid: parent for cid, parent in rows}


def test_threads_paginate_and_request_newest_first(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]
) -> None:
    result = sync_video_comments(db_session, fake_api, videos["vidFeb2026a"], max_threads=2000, now=NOW)

    thread_calls = fake_api.calls_to("commentThreads")
    assert [c.get("pageToken") for c in thread_calls] == [None, "THREADS2"]
    assert all(c["order"] == "time" and c["maxResults"] == 100 for c in thread_calls)
    assert result.new_threads == 3 and not result.cap_hit
    assert videos["vidFeb2026a"].comments_fetched_at == NOW


def test_replies_beyond_the_five_included_are_fetched_by_parent_id(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]
) -> None:
    sync_video_comments(db_session, fake_api, videos["vidFeb2026a"], max_threads=2000, now=NOW)

    # Only UgxFeb1 (7 replies, 5 included) needs comments.list; UgxFeb2 had all 2 included.
    assert [(c["parentId"], c.get("pageToken")) for c in fake_api.calls_to("comments")] == [
        ("UgxFeb1", None),
        ("UgxFeb1", "REPLIES2"),
    ]
    rows = stored(db_session, "vidFeb2026a")
    assert sorted(cid for cid, parent in rows.items() if parent == "UgxFeb1") == [f"UgxFeb1.r{i}" for i in range(1, 8)]
    assert sorted(cid for cid, parent in rows.items() if parent == "UgxFeb2") == ["UgxFeb2.r1", "UgxFeb2.r2"]
    assert sorted(cid for cid, parent in rows.items() if parent is None) == ["UgxFeb1", "UgxFeb2", "UgxFeb3"]


def test_comment_fields_are_stored(db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]) -> None:
    sync_video_comments(db_session, fake_api, videos["vidFeb2026a"], max_threads=2000, now=NOW)

    comment = db_session.get(Comment, "UgxFeb1")
    assert comment is not None
    assert comment.text == "Best video of the year, great editing"
    assert comment.like_count == 42
    assert comment.published_at == datetime(2026, 2, 20, 10, tzinfo=timezone.utc)


def test_comments_disabled_skips_video_without_failing(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]
) -> None:
    result = sync_video_comments(db_session, fake_api, videos["vidJan2026a"], max_threads=2000, now=NOW)

    assert result.skip_reason == "comments_disabled"
    assert videos["vidJan2026a"].skip_reason == "comments_disabled"
    assert stored(db_session, "vidJan2026a") == {}


@pytest.mark.parametrize(("cap", "thread_calls"), [(1, 1), (2, 1)])
def test_thread_cap_is_reported_and_stops_paging(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video], cap: int, thread_calls: int
) -> None:
    result = sync_video_comments(db_session, fake_api, videos["vidFeb2026a"], max_threads=cap, now=NOW)

    assert result.cap_hit
    assert result.new_threads == cap
    assert len(fake_api.calls_to("commentThreads")) == thread_calls
    assert videos["vidFeb2026a"].comments_capped  # persisted: cached comments stay marked as partial


def test_capped_flag_survives_a_later_uncapped_refresh(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]
) -> None:
    video = videos["vidFeb2026a"]
    sync_video_comments(db_session, fake_api, video, max_threads=1, now=NOW)
    fake_api.threads[("vidFeb2026a", None)] = "comment_threads/vidFeb2026a_new.json"

    result = sync_video_comments(db_session, fake_api, video, max_threads=2000, now=NOW + timedelta(days=2))

    assert not result.cap_hit
    assert video.comments_capped  # the threads skipped by the first pass are still missing


def test_incremental_refresh_stops_at_first_stored_thread(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]
) -> None:
    video = videos["vidFeb2026a"]
    sync_video_comments(db_session, fake_api, video, max_threads=2000, now=NOW)
    fake_api.calls.clear()
    fake_api.threads[("vidFeb2026a", None)] = "comment_threads/vidFeb2026a_new.json"

    result = sync_video_comments(db_session, fake_api, video, max_threads=2000, now=NOW + timedelta(days=2))

    assert result.new_threads == 1
    assert [c.get("pageToken") for c in fake_api.calls_to("commentThreads")] == [None]  # THREADS2 not fetched
    assert "UgxFeb4" in stored(db_session, "vidFeb2026a")


def test_interrupted_first_pass_keeps_data_and_resumes_without_gaps(
    db_session: Session, fake_api: FakeYouTubeApi, videos: dict[str, Video]
) -> None:
    video = videos["vidFeb2026a"]
    fake_api.threads[("vidFeb2026a", "THREADS2")] = YouTubeApiError("boom", status=500)

    with pytest.raises(YouTubeApiError):
        sync_video_comments(db_session, fake_api, video, max_threads=2000, now=NOW)
    db_session.rollback()

    assert {"UgxFeb3", "UgxFeb2"} <= set(stored(db_session, "vidFeb2026a"))  # page 1 kept
    assert video.comments_fetched_at is None  # pass not marked complete

    fake_api.threads[("vidFeb2026a", "THREADS2")] = "comment_threads/vidFeb2026a_page2.json"
    result = sync_video_comments(db_session, fake_api, video, max_threads=2000, now=NOW)

    assert result.new_threads == 1  # page 1 threads skipped as known, paging continued
    assert "UgxFeb1" in stored(db_session, "vidFeb2026a")
