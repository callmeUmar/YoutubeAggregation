"""Sync a channel's uploads and select videos per period."""

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.db.models import Channel, Video
from backend.periods import Period
from backend.youtube.client import YouTubeApi
from backend.youtube.timeparse import parse_yt_datetime

PLAYLIST_PAGE_SIZE = 50  # API maximum for playlistItems.list and videos.list


def uploads_need_sync(channel: Channel, since: datetime, now: datetime, refresh_hours: int) -> bool:
    """Sync if the range reaches further back than ever synced, or the last sync is stale."""
    if channel.synced_from is None or channel.synced_from > since:
        return True
    return channel.last_refreshed_at is None or now - channel.last_refreshed_at >= timedelta(hours=refresh_hours)


def sync_uploads(session: Session, api: YouTubeApi, channel: Channel, since: datetime, now: datetime) -> int:
    """Page the uploads playlist (newest first) until videos are older than `since`.

    Returns the number of videos stored or updated. Commits after each page.
    """
    stored = 0
    page_token: str | None = None
    while True:
        page = api.list(
            "playlistItems",
            part="contentDetails",
            playlistId=channel.uploads_playlist_id,
            maxResults=PLAYLIST_PAGE_SIZE,
            pageToken=page_token,
        )
        dates = _published_dates(page.get("items") or [])
        wanted = [vid for vid, published in dates.items() if published >= since]
        if wanted:
            stored += _store_video_details(session, api, channel.id, wanted)
        session.commit()
        page_token = page.get("nextPageToken")
        if not page_token or (dates and min(dates.values()) < since):
            break
    channel.last_refreshed_at = now
    channel.synced_from = since if channel.synced_from is None else min(channel.synced_from, since)
    session.commit()
    return stored


def _published_dates(items: list[dict[str, Any]]) -> dict[str, datetime]:
    """videoId -> publish date. Private/deleted uploads have no videoPublishedAt; skip them."""
    dates: dict[str, datetime] = {}
    for item in items:
        details = item.get("contentDetails", {})
        if details.get("videoId") and details.get("videoPublishedAt"):
            dates[details["videoId"]] = parse_yt_datetime(details["videoPublishedAt"])
    return dates


def _store_video_details(session: Session, api: YouTubeApi, channel_id: str, video_ids: list[str]) -> int:
    response = api.list("videos", part="snippet,statistics", id=",".join(video_ids), maxResults=PLAYLIST_PAGE_SIZE)
    items: list[dict[str, Any]] = response.get("items") or []
    for item in items:
        upsert_video(session, channel_id, item)
    return len(items)


def upsert_video(session: Session, channel_id: str, item: dict[str, Any]) -> Video:
    snippet, stats = item.get("snippet", {}), item.get("statistics", {})
    video = session.get(Video, item["id"]) or Video(id=item["id"], channel_id=channel_id)
    video.title = snippet.get("title", "")[:255]
    video.published_at = parse_yt_datetime(snippet["publishedAt"])
    video.comment_count = int(stats["commentCount"]) if "commentCount" in stats else None
    session.add(video)
    return video


def videos_in_period(session: Session, channel_id: str, period: Period, cap: int) -> tuple[list[Video], bool]:
    """Newest-first videos published within `period`, at most `cap`; flag says if more existed."""
    rows = session.scalars(
        select(Video)
        .where(
            Video.channel_id == channel_id,
            Video.published_at >= period.start_utc,
            Video.published_at < period.end_utc_exclusive,
        )
        .order_by(Video.published_at.desc())
        .limit(cap + 1)
    ).all()
    return list(rows[:cap]), len(rows) > cap
