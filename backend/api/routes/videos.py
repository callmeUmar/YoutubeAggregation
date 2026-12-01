"""GET /videos: the videos an analysis of a channel and two periods would use."""

from typing import Annotated

from fastapi import APIRouter, Query, Request

from backend.api.deps import SessionDep
from backend.api.errors import ApiError
from backend.api.schemas import ApiErrorCode, ErrorResponse, PeriodId, VideoQuery, VideoSummary, thumbnail_url
from backend.api.services import Services
from backend.youtube.channels import resolve_channel
from backend.youtube.collector import CollectionReport, sync_and_select
from backend.youtube.errors import YouTubeError

router = APIRouter(tags=["videos"])
ERRORS = {status: {"model": ErrorResponse} for status in (404, 422, 429, 500)}


@router.get("/videos", response_model=list[VideoSummary], responses=ERRORS)
def list_videos(query: Annotated[VideoQuery, Query()], request: Request, session: SessionDep) -> list[VideoSummary]:
    """The newest videos (up to MAX_VIDEOS_PER_PERIOD) in each period, period A first, oldest first.

    Same selection, quota rules and errors as POST /analyses. If the quota runs
    out, cached videos are returned; with nothing cached it is QUOTA_EXHAUSTED.
    """
    services: Services = request.app.state.services
    api = services.youtube_api()
    periods = {"A": query.period_a.to_period(), "B": query.period_b.to_period()}
    try:
        channel = resolve_channel(session, api, query.channel)
        report = CollectionReport(channel_id=channel.id)
        videos = {v.id: v for v in sync_and_select(session, api, channel, periods, services.settings, report)}
    except YouTubeError as exc:
        session.rollback()
        raise ApiError.from_youtube(exc) from exc

    if report.quota_exhausted and not videos:
        raise ApiError(ApiErrorCode.QUOTA_EXHAUSTED)

    labels: tuple[PeriodId, PeriodId] = ("A", "B")
    return [
        VideoSummary(
            id=video_id,
            title=videos[video_id].title,
            published_at=videos[video_id].published_at,
            thumbnail_url=thumbnail_url(video_id),
            period=label,
        )
        for label in labels
        for video_id in reversed(report.periods[label].video_ids)  # selection is newest first
    ]
