"""One analysis job: fetch -> label -> keywords -> aggregate, with progress.

| Progress | Phase    | Step                                         |
|----------|----------|----------------------------------------------|
| 2        | videos   | Listing videos                               |
| 5-50     | comments | Fetching comments (n of N videos)            |
| 50       | mood     | Loading the sentiment model (only if needed) |
| 50-90    | mood     | Analyzing sentiment (n of N new comments)    |
| 92       | keywords | Finding keywords                             |
| 96       | keywords | Saving results                               |
| 100      | keywords | Done                                         |

`comments_found` counts the comments collected so far (live during the
comments phase, final afterwards), so the UI can say "Reading 6,602 comments".

Failure rules:
- No comments at all, and the quota ran out: `quota_exhausted`. A channel
  with no cached data must not look like "no comments".
- No videos in either period: `no_videos_in_range`.
- Videos exist but none has comments (disabled or empty): `comments_disabled_all`.
- Quota ran out but cached comments exist: a normal result with `quotaLimited`.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.orm import Session, sessionmaker

from backend.analysis.keywords import extract_keywords
from backend.analysis.labels import label_missing, stored_labels
from backend.analysis.types import CommentText
from backend.api.schemas import DateRange, channel_info
from backend.db.models import Analysis, AnalysisComment, AnalysisStatus, Channel, Comment, ErrorCode, Video
from backend.db.types import utcnow
from backend.jobs.aggregate import CommentFacts, PeriodData, VideoFacts, build_result
from backend.jobs.runner import JobCancelled, JobRunner
from backend.youtube.collector import CollectionReport, sync_and_select, sync_comments
from backend.youtube.errors import YouTubeError

if TYPE_CHECKING:
    from backend.api.services import Services

log = logging.getLogger(__name__)

INSERT_CHUNK = 2000
RESTART_MESSAGE = "The server restarted while this analysis was running. Run it again."
YOUTUBE_JOB_ERRORS = {
    "channel_not_found": ErrorCode.channel_not_found,
    "quota_exhausted": ErrorCode.quota_exhausted,
    "rate_limited": ErrorCode.rate_limited,
}


def analysis_key(
    channel_id: str, period_a: DateRange, period_b: DateRange, group_by: str, excluded: Sequence[str] = ()
) -> str:
    """Deterministic: the same channel, periods, grouping and video selection share one analysis.

    Excluded videos are appended (sorted) only when there are some, so keys of
    analyses without exclusions are unchanged.
    """
    dates = (period_a.start, period_a.end, period_b.start, period_b.end)
    parts = [channel_id, *(d.isoformat() for d in dates), group_by]
    if excluded:
        parts.append(",".join(sorted(set(excluded))))
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


class AnalysisFailed(Exception):
    def __init__(self, code: ErrorCode, message: str | None = None) -> None:
        super().__init__(message or code.value)
        self.code = code
        self.message = message


class Progress:
    """Writes status/progress/step/phase from short sessions of its own, at most every `interval` s.

    A new phase is always written at once. Every update also checks for
    shutdown, so a job stops within one batch.
    """

    def __init__(self, session_factory: sessionmaker[Session], key: str, runner: JobRunner, interval: float = 0.5):
        self._factory = session_factory
        self._key = key
        self._runner = runner
        self._interval = interval
        self._last: tuple[int, str, str, int | None] | None = None
        self._written_at = 0.0

    def __call__(
        self, progress: int, step: str, *, phase: str, comments_found: int | None = None, force: bool = False
    ) -> None:
        self._runner.check()
        state = (progress, step, phase, comments_found)
        if state == self._last:
            return
        now = time.monotonic()
        new_phase = self._last is None or self._last[2] != phase
        if not (force or new_phase) and now - self._written_at < self._interval:
            return
        values: dict[str, object] = {
            "status": AnalysisStatus.running,
            "progress": progress,
            "step": step,
            "phase": phase,
            "updated_at": utcnow(),
        }
        if comments_found is not None:
            values["comments_found"] = comments_found
        with self._factory() as session:
            session.execute(update(Analysis).where(Analysis.key == self._key).values(**values))
            session.commit()
        self._last, self._written_at = state, now


def run_analysis(key: str, services: Services) -> None:
    """Entry point for the job runner. Never raises: failures are stored on the row."""
    progress = Progress(services.session_factory, key, services.runner)
    try:
        with services.session_factory() as session:
            _run(session, key, services, progress)
    except AnalysisFailed as exc:
        _fail(services.session_factory, key, exc.code, exc.message)
    except YouTubeError as exc:
        code = YOUTUBE_JOB_ERRORS.get(exc.code, ErrorCode.internal)
        if code is ErrorCode.internal:
            log.error("analysis %s: YouTube failure: %s (status=%s, reason=%s)", key, exc, exc.status, exc.reason)
        _fail(services.session_factory, key, code, exc.public_message)
    except JobCancelled:
        _fail(services.session_factory, key, ErrorCode.internal, RESTART_MESSAGE)
    except Exception:
        log.exception("analysis %s failed", key)
        _fail(services.session_factory, key, ErrorCode.internal, None)


def _run(session: Session, key: str, services: Services, progress: Progress) -> None:
    analysis = session.get(Analysis, key)
    if analysis is None:
        return
    channel = session.get(Channel, analysis.channel_id)
    assert channel is not None  # FK
    ranges = {
        "A": DateRange(start=analysis.period_a_from, end=analysis.period_a_to),
        "B": DateRange(start=analysis.period_b_from, end=analysis.period_b_to),
    }
    progress(2, "Listing videos", phase="videos", force=True)

    api = services.youtube_api()
    report = CollectionReport(channel_id=channel.id)
    excluded = frozenset(analysis.excluded_video_ids or ())
    periods_by_label = {label: r.to_period() for label, r in ranges.items()}
    videos = sync_and_select(session, api, channel, periods_by_label, services.settings, report, excluded=excluded)
    selected_ids = [v.id for v in videos]

    def on_collect(step: str, done: int, total: int) -> None:
        if step == "fetching_comments" and total:
            found = _count_comments(session, selected_ids)
            progress(5 + 45 * done // total, f"Fetching comments ({done} of {total} videos)", phase="comments",
                     comments_found=found)

    sync_comments(session, api, videos, services.settings, utcnow(), report, on_collect)
    periods = _gather(session, report, ranges)
    _check_something_to_analyze(periods, report)

    all_comments = [c for data in periods.values() for c in data.comments]
    total_comments = len(all_comments)
    texts = _texts(session, [c.id for c in all_comments])
    labels = stored_labels(session, list(texts), services.labeler.version)
    missing = [CommentText(i, texts[i]) for i in texts if i not in labels]
    progress(50, "Reading the mood of each comment", phase="mood", comments_found=total_comments, force=True)
    if missing:
        if services.labeler.warm_up is not None:
            progress(50, "Loading the sentiment model", phase="mood", force=True)
            services.labeler.warm_up()

        def on_label(done: int, total: int) -> None:
            progress(50 + 40 * done // max(total, 1), f"Analyzing sentiment ({done:,} of {total:,} new comments)",
                     phase="mood")

        labels.update(label_missing(session, missing, services.labeler, on_progress=on_label))

    for data in periods.values():
        data.comments = [CommentFacts(c.id, c.video_id, labels[c.id].label, c.like_count) for c in data.comments]

    progress(92, "Finding keywords", phase="keywords", force=True)
    for data in periods.values():
        data.keywords = extract_keywords(
            [CommentText(c.id, texts[c.id]) for c in data.comments],
            min_mentions=services.keyword_min_mentions,
            top_n=services.keywords_per_period,
        )

    progress(96, "Saving results", phase="keywords", force=True)
    result = build_result(
        key,
        channel_info(channel.id, channel.handle, channel.title),
        utcnow(),
        periods,  # type: ignore[arg-type]
        quota_limited=report.quota_exhausted,
    )
    _save(session, key, periods, result.model_dump(mode="json", by_alias=True), total_comments)


def _gather(session: Session, report: CollectionReport, ranges: dict[str, DateRange]) -> dict[str, PeriodData]:
    """The selected videos per period, and the stored comments of those not skipped."""
    periods: dict[str, PeriodData] = {}
    for label, date_range in ranges.items():
        selected = report.periods[label]
        videos = {v.id: v for v in session.scalars(select(Video).where(Video.id.in_(selected.video_ids)))}
        facts = [
            VideoFacts(v.id, v.published_at, skipped=v.skip_reason is not None, capped=bool(v.comments_capped))
            for v in (videos[i] for i in selected.video_ids)
        ]
        analyzed = [v.id for v in facts if not v.skipped]
        rows = session.execute(
            select(Comment.id, Comment.video_id, Comment.like_count).where(Comment.video_id.in_(analyzed))
        ).all()
        comments = [CommentFacts(cid, vid, "neutral", likes) for cid, vid, likes in rows]  # labels filled in later
        periods[label] = PeriodData(date_range, facts, comments, video_cap_hit=selected.cap_hit)
    return periods


def _check_something_to_analyze(periods: dict[str, PeriodData], report: CollectionReport) -> None:
    if any(data.comments for data in periods.values()):
        return
    if report.quota_exhausted:
        raise AnalysisFailed(ErrorCode.quota_exhausted)
    videos = [v for data in periods.values() for v in data.videos]
    if not videos:
        raise AnalysisFailed(ErrorCode.no_videos_in_range)
    if all(v.skipped for v in videos):
        raise AnalysisFailed(ErrorCode.comments_disabled_all)
    raise AnalysisFailed(
        ErrorCode.comments_disabled_all, f"None of the {len(videos)} videos in these periods has any comments yet."
    )


def _count_comments(session: Session, video_ids: Sequence[str]) -> int:
    """Comments stored so far for the selected videos (the live count while fetching)."""
    return session.scalar(select(func.count()).select_from(Comment).where(Comment.video_id.in_(video_ids))) or 0


def _texts(session: Session, comment_ids: Sequence[str]) -> dict[str, str]:
    texts: dict[str, str] = {}
    for start in range(0, len(comment_ids), 500):
        chunk = comment_ids[start : start + 500]
        texts.update(session.execute(select(Comment.id, Comment.text).where(Comment.id.in_(chunk))).tuples().all())
    return {i: texts[i] for i in comment_ids}  # keep a stable order


def _save(
    session: Session, key: str, periods: dict[str, PeriodData], result_json: dict[str, object], comments_found: int
) -> None:
    session.execute(delete(AnalysisComment).where(AnalysisComment.analysis_key == key))
    rows = [
        {"analysis_key": key, "comment_id": c.id, "period": label, "sentiment": c.sentiment}
        for label, data in periods.items()
        for c in data.comments
    ]
    for start in range(0, len(rows), INSERT_CHUNK):
        session.execute(insert(AnalysisComment), rows[start : start + INSERT_CHUNK])
    session.execute(
        update(Analysis)
        .where(Analysis.key == key)
        .values(
            status=AnalysisStatus.done,
            progress=100,
            step="Done",
            phase="keywords",
            comments_found=comments_found,
            error_code=None,
            error_message=None,
            result_json=result_json,
            updated_at=utcnow(),
        )
    )
    session.commit()


def _fail(session_factory: sessionmaker[Session], key: str, code: ErrorCode, message: str | None) -> None:
    with session_factory() as session:
        session.execute(
            update(Analysis)
            .where(Analysis.key == key)
            .values(status=AnalysisStatus.error, error_code=code, error_message=message, updated_at=utcnow())
        )
        session.commit()


def recover_interrupted(session_factory: sessionmaker[Session]) -> int:
    """At startup: jobs left queued/running by a previous process can't finish; fail them."""
    with session_factory() as session:
        result = session.execute(
            update(Analysis)
            .where(Analysis.status.in_([AnalysisStatus.queued, AnalysisStatus.running]))
            .values(
                status=AnalysisStatus.error,
                error_code=ErrorCode.internal,
                error_message=RESTART_MESSAGE,
                updated_at=utcnow(),
            )
        )
        session.commit()
        return result.rowcount or 0
