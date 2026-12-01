"""Collect everything an analysis needs for one channel and a set of periods.

Steps: sync uploads (if stale or the range is new) -> pick up to N newest videos
per period -> fetch/refresh comments for each selected video (if stale).
When the quota soft limit is reached, collection stops calling the API and
continues with whatever is already stored (`report.quota_exhausted = True`).
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import TypeVar

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.db.models import Channel, Video
from backend.db.types import utcnow
from backend.periods import Period, earliest_start
from backend.youtube.client import YouTubeApi
from backend.youtube.comments import sync_video_comments
from backend.youtube.errors import QuotaExhausted
from backend.youtube.videos import sync_uploads, uploads_need_sync, videos_in_period

T = TypeVar("T")

ProgressCallback = Callable[[str, int, int], None]  # (step, done, total)


class PeriodVideos(BaseModel):
    video_ids: list[str] = Field(default_factory=list)
    cap_hit: bool = False  # more than `max_videos_per_period` videos in range


class SkippedVideo(BaseModel):
    video_id: str
    reason: str  # e.g. "comments_disabled", "video_not_found"


class CollectionReport(BaseModel):
    channel_id: str
    periods: dict[str, PeriodVideos] = Field(default_factory=dict)
    threads_cap_hit: list[str] = Field(default_factory=list)  # video IDs that hit the per-video cap
    skipped_videos: list[SkippedVideo] = Field(default_factory=list)
    api_units_used: int = 0
    quota_exhausted: bool = False  # stopped calling the API; result uses cached data


def collect(
    session: Session,
    api: YouTubeApi,
    channel: Channel,
    periods: dict[str, Period],
    settings: Settings,
    on_progress: ProgressCallback | None = None,
    now: datetime | None = None,
    excluded: frozenset[str] = frozenset(),
) -> CollectionReport:
    now = now or utcnow()
    progress = on_progress or (lambda _step, _done, _total: None)
    report = CollectionReport(channel_id=channel.id)

    progress("listing_videos", 0, 1)
    videos = sync_and_select(session, api, channel, periods, settings, report, now, excluded)
    sync_comments(session, api, videos, settings, now, report, progress)

    report.api_units_used = getattr(api, "units_used", 0)
    return report


def sync_and_select(
    session: Session,
    api: YouTubeApi,
    channel: Channel,
    periods: dict[str, Period],
    settings: Settings,
    report: CollectionReport,
    now: datetime | None = None,
    excluded: frozenset[str] = frozenset(),
) -> list[Video]:
    """Sync the uploads list if needed, then pick each period's videos.

    The one place that decides which videos an analysis uses: the newest
    `max_videos_per_period` per period, minus `excluded` (videos the viewer
    unticked). GET /videos shows the same selection. Fills `report.periods`
    (newest first) and sets `report.quota_exhausted` if the sync was refused.
    """
    now = now or utcnow()
    since = earliest_start(periods)
    if uploads_need_sync(channel, since, now, settings.channel_refresh_hours):
        _guard_quota(session, report, lambda: sync_uploads(session, api, channel, since, now))
    return _select_videos(session, channel.id, periods, settings.max_videos_per_period, report, excluded)


def _select_videos(
    session: Session,
    channel_id: str,
    periods: dict[str, Period],
    cap: int,
    report: CollectionReport,
    excluded: frozenset[str] = frozenset(),
) -> list[Video]:
    selected: dict[str, Video] = {}
    for label, period in periods.items():
        videos, cap_hit = videos_in_period(session, channel_id, period, cap)
        videos = [v for v in videos if v.id not in excluded]  # cap_hit still describes the period
        report.periods[label] = PeriodVideos(video_ids=[v.id for v in videos], cap_hit=cap_hit)
        selected.update((v.id, v) for v in videos)
    return list(selected.values())


def sync_comments(
    session: Session,
    api: YouTubeApi,
    videos: list[Video],
    settings: Settings,
    now: datetime,
    report: CollectionReport,
    progress: ProgressCallback,
) -> None:
    stale_after = timedelta(hours=settings.channel_refresh_hours)
    for done, video in enumerate(videos):
        progress("fetching_comments", done, len(videos))
        is_fresh = video.comments_fetched_at is not None and now - video.comments_fetched_at < stale_after
        if not report.quota_exhausted and not is_fresh:
            result = _guard_quota(
                session,
                report,
                lambda v=video, d=done: sync_video_comments(
                    session,
                    api,
                    v,
                    settings.max_threads_per_video,
                    now,
                    on_page=lambda: progress("fetching_comments", d, len(videos)),
                ),
            )
            if result is not None and result.cap_hit:
                report.threads_cap_hit.append(video.id)
        if video.skip_reason:
            report.skipped_videos.append(SkippedVideo(video_id=video.id, reason=video.skip_reason))
    progress("fetching_comments", len(videos), len(videos))


def _guard_quota(session: Session, report: CollectionReport, action: Callable[[], T]) -> T | None:
    """Run `action`; on QuotaExhausted drop its uncommitted work and flag the report."""
    try:
        return action()
    except QuotaExhausted:
        session.rollback()
        report.quota_exhausted = True
        return None
