"""Fetch a video's comment threads and replies.

- `commentThreads.list` with order=time (newest thread first), 100 per page.
- A thread includes at most 5 replies; when `totalReplyCount` is higher, all
  replies are fetched with `comments.list(parentId=...)`.
- Incremental: once a video has had one *completed* pass
  (`Video.comments_fetched_at` set), later passes stop at the first thread
  already stored. An interrupted first pass is resumed with a full pass that
  skips stored threads instead, so it never leaves a permanent gap.
- Known limitation: new replies on threads already stored are not picked up by
  an incremental pass (threads are ordered by creation, not activity).
- Pages are committed as they arrive, so a failure keeps what was fetched.
"""

from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Comment, Video
from backend.youtube.client import YouTubeApi
from backend.youtube.errors import CommentsDisabled, VideoNotFound
from backend.youtube.timeparse import parse_yt_datetime

THREAD_PAGE_SIZE = 100
INCLUDED_REPLIES = 5


class VideoSyncResult(BaseModel):
    video_id: str
    new_threads: int = 0
    replies_stored: int = 0
    cap_hit: bool = False
    skip_reason: str | None = None


def sync_video_comments(
    session: Session,
    api: YouTubeApi,
    video: Video,
    max_threads: int,
    now: datetime,
    on_page: Callable[[], None] | None = None,
) -> VideoSyncResult:
    """Fetch a video's new comment threads. `on_page` runs after each stored page (live progress)."""
    result = VideoSyncResult(video_id=video.id)
    try:
        _page_threads(session, api, video, max_threads, result, on_page)
    except (CommentsDisabled, VideoNotFound) as exc:
        result.skip_reason = exc.code
    video.skip_reason = result.skip_reason
    video.comments_capped = bool(video.comments_capped) or result.cap_hit
    video.comments_fetched_at = now
    session.commit()
    return result


def _page_threads(
    session: Session,
    api: YouTubeApi,
    video: Video,
    max_threads: int,
    result: VideoSyncResult,
    on_page: Callable[[], None] | None = None,
) -> None:
    """Per page: make every API call first, then write and commit.

    No write transaction is ever open during an API call. That matters on
    SQLite: the quota meter records units from a separate session, which would
    otherwise block on our write lock.
    """
    known = _stored_thread_ids(session, video.id)
    stop_at_known = video.comments_fetched_at is not None
    page_token: str | None = None
    while True:
        page = api.list(
            "commentThreads",
            part="snippet,replies",
            videoId=video.id,
            order="time",
            maxResults=THREAD_PAGE_SIZE,
            textFormat="plainText",
            pageToken=page_token,
        )
        page_token = page.get("nextPageToken")
        room = max_threads - result.new_threads
        threads, stop = _select_new_threads(page.get("items") or [], known, stop_at_known, room)
        fetched = [(thread, _thread_replies(api, thread)) for thread in threads]
        for thread, replies in fetched:
            _store_thread(session, video.id, thread, replies, result)
        session.commit()
        if on_page:
            on_page()
        if stop == "known" or (stop is None and not page_token):
            return
        if stop == "cap" or result.new_threads >= max_threads:
            # Cap reached with more threads left: don't spend a unit to look further.
            result.cap_hit = True
            return


def _select_new_threads(
    items: list[dict[str, Any]], known: set[str], stop_at_known: bool, room: int
) -> tuple[list[dict[str, Any]], str | None]:
    """Threads on this page to store, plus why paging must stop ("known", "cap" or None)."""
    selected: list[dict[str, Any]] = []
    for thread in items:
        if thread["id"] in known:
            if stop_at_known:
                return selected, "known"
            continue
        if len(selected) >= room:
            return selected, "cap"
        selected.append(thread)
    return selected, None


def _stored_thread_ids(session: Session, video_id: str) -> set[str]:
    rows = session.scalars(select(Comment.id).where(Comment.video_id == video_id, Comment.parent_id.is_(None)))
    return set(rows)


def _thread_replies(api: YouTubeApi, thread: dict[str, Any]) -> list[dict[str, Any]]:
    """All replies of a thread: the included ones, or a full comments.list fetch if truncated."""
    included: list[dict[str, Any]] = thread.get("replies", {}).get("comments", [])
    total = int(thread["snippet"].get("totalReplyCount", 0))
    return _fetch_all_replies(api, thread["id"]) if total > len(included) else included


def _store_thread(
    session: Session, video_id: str, thread: dict[str, Any], replies: list[dict[str, Any]], result: VideoSyncResult
) -> None:
    top = thread["snippet"]["topLevelComment"]
    _upsert_comment(session, video_id, top, parent_id=None)
    session.flush()  # parent row must exist before its replies (FK)
    for reply in replies:
        _upsert_comment(session, video_id, reply, parent_id=top["id"])
    result.new_threads += 1
    result.replies_stored += len(replies)


def _fetch_all_replies(api: YouTubeApi, parent_id: str) -> list[dict[str, Any]]:
    replies: list[dict[str, Any]] = []
    page_token: str | None = None
    while True:
        page = api.list(
            "comments",
            part="snippet",
            parentId=parent_id,
            maxResults=THREAD_PAGE_SIZE,
            textFormat="plainText",
            pageToken=page_token,
        )
        replies.extend(page.get("items") or [])
        page_token = page.get("nextPageToken")
        if not page_token:
            return replies


def _upsert_comment(session: Session, video_id: str, item: dict[str, Any], parent_id: str | None) -> None:
    snippet = item["snippet"]
    comment = session.get(Comment, item["id"]) or Comment(id=item["id"], video_id=video_id)
    comment.parent_id = parent_id
    comment.text = snippet.get("textOriginal") or snippet.get("textDisplay", "")
    comment.author_name = (snippet.get("authorDisplayName") or "")[:255] or None
    comment.like_count = int(snippet.get("likeCount", 0))
    comment.published_at = parse_yt_datetime(snippet["publishedAt"])
    session.add(comment)
