"""POST /analyses, GET /analyses/{key}, GET /analyses/{key}/comments (see frontend/docs/api-contract.md)."""

from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import delete

from backend.api.deps import SessionDep
from backend.api.errors import ApiError, job_error_body
from backend.api.evidence import comment_page
from backend.api.schemas import (
    AnalysisJob,
    AnalysisProgress,
    AnalysisRequest,
    AnalysisResult,
    ApiErrorCode,
    CommentPage,
    CommentQuery,
    ErrorResponse,
)
from backend.api.services import Services
from backend.db.models import Analysis, AnalysisComment, AnalysisStatus, ErrorCode
from backend.db.types import utcnow
from backend.jobs.pipeline import analysis_key, run_analysis
from backend.youtube.channels import resolve_channel
from backend.youtube.errors import YouTubeError

router = APIRouter(tags=["analyses"])
ERRORS = {status: {"model": ErrorResponse} for status in (404, 422, 429, 500)}
OUTDATED_MESSAGE = "This analysis was saved by an older version of the app. Run it again."


def _services(request: Request) -> Services:
    services: Services = request.app.state.services
    return services


def stored_result(analysis: Analysis) -> AnalysisResult | None:
    """The saved result, or None if it doesn't match the current contract (saved by an older version)."""
    try:
        return AnalysisResult.model_validate(analysis.result_json)
    except ValidationError:
        return None


def job_view(analysis: Analysis) -> AnalysisJob:
    status, error, result = analysis.status, None, None
    if status is AnalysisStatus.done:
        result = stored_result(analysis)
        if result is None:
            status = AnalysisStatus.error
            error = job_error_body(ErrorCode.internal, OUTDATED_MESSAGE)
    elif status is AnalysisStatus.error:
        error = job_error_body(analysis.error_code or ErrorCode.internal, analysis.error_message)
    return AnalysisJob(
        key=analysis.key,
        status=status,
        step=analysis.step,
        progress=progress_view(analysis),
        error=error,
        result=result,
    )


def progress_view(analysis: Analysis) -> AnalysisProgress | None:
    """The row's live progress; None until the job has started a phase (queued)."""
    if analysis.phase is None:
        return None
    return AnalysisProgress(
        phase=analysis.phase,  # type: ignore[arg-type]
        videos_done=analysis.videos_done,
        videos_total=analysis.videos_total,
        comments_found=analysis.comments_found,
        comments_labeled=analysis.comments_labeled,
        comments_to_label=analysis.comments_to_label,
        updated_at=analysis.updated_at,
    )


def _reusable(analysis: Analysis, now: datetime, ttl_hours: int) -> bool:
    if analysis.status in (AnalysisStatus.queued, AnalysisStatus.running):
        return True
    return (
        analysis.status is AnalysisStatus.done
        and analysis.updated_at >= now - timedelta(hours=ttl_hours)
        and stored_result(analysis) is not None
    )


@router.post("/analyses", status_code=202, response_model=AnalysisJob, responses=ERRORS)
def start_analysis(body: AnalysisRequest, request: Request, response: Response, session: SessionDep) -> AnalysisJob:
    """Start an analysis, or return the running / recent one for the same input (200)."""
    services = _services(request)
    try:
        channel = resolve_channel(session, services.youtube_api(), body.channel)
    except YouTubeError as exc:
        session.rollback()
        raise ApiError.from_youtube(exc) from exc

    key = analysis_key(channel.id, body.period_a, body.period_b, body.group_by, body.excluded_video_ids)
    with services.start_lock:
        analysis = session.get(Analysis, key)
        if analysis is not None and _reusable(analysis, utcnow(), services.settings.analysis_ttl_hours):
            response.status_code = 200
            return job_view(analysis)
        if analysis is None:
            analysis = Analysis(
                key=key,
                channel_id=channel.id,
                period_a_from=body.period_a.start,
                period_a_to=body.period_a.end,
                period_b_from=body.period_b.start,
                period_b_to=body.period_b.end,
                excluded_video_ids=body.excluded_video_ids or None,
            )
            session.add(analysis)
        else:  # failed, or older than the TTL: run again under the same key
            session.execute(delete(AnalysisComment).where(AnalysisComment.analysis_key == key))
        analysis.status = AnalysisStatus.queued
        analysis.progress = 0
        analysis.step = "Queued"
        analysis.phase = None
        analysis.comments_found = None
        analysis.videos_done = analysis.videos_total = None
        analysis.comments_labeled = analysis.comments_to_label = None
        analysis.error_code = None
        analysis.error_message = None
        analysis.result_json = None
        session.commit()
        job = job_view(analysis)
        services.runner.submit(run_analysis, key, services)
    return job


@router.get("/analyses/{key}", response_model=AnalysisJob, responses=ERRORS)
def get_analysis(key: str, session: SessionDep) -> AnalysisJob:
    """Poll an analysis: status, progress, step, then `result` or `error`."""
    analysis = session.get(Analysis, key)
    if analysis is None:
        raise ApiError(ApiErrorCode.NOT_FOUND, "No analysis with this key.")
    return job_view(analysis)


@router.get("/analyses/{key}/comments", response_model=CommentPage, responses=ERRORS)
def list_comments(key: str, query: Annotated[CommentQuery, Query()], session: SessionDep) -> CommentPage:
    """The comments behind a dashboard number, filtered and paged."""
    analysis = session.get(Analysis, key)
    if analysis is None or analysis.status is not AnalysisStatus.done:
        raise ApiError(ApiErrorCode.NOT_FOUND, "No finished analysis with this key.")
    return comment_page(session, key, query)
