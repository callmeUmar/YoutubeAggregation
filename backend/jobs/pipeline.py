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

Live counts for the analyzing screen (the job's `progress` object):
- comments phase: `videos_done` of `videos_total`, and `comments_found` so far
  (updated per page of comments, so a long video doesn't look stuck);
- mood phase: `comments_labeled` of `comments_to_label`, which counts only the
  comments that need the model (already-labeled ones are skipped).
`Progress` writes them at most every 2 seconds, or at once on a new phase.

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
from collections.abc import Callable, Sequence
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
PROGRESS_INTERVAL = 2.0  # seconds between progress writes within a phase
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
    """The job's live progress, written to its row from short sessions of its own.

    Each call merges its values into the current state, and a write sends the
    whole state. A new phase (or `force`) is written at once. Otherwise writes
    are at most `interval` seconds apart: one small UPDATE per batch or page at
    most, never one per comment. Every call also checks for shutdown, so a job
    stops within one batch.
    """

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        key: str,
        runner: JobRunner,
        interval: float = PROGRESS_INTERVAL,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._factory = session_factory
        self._key = key
        self._runner = runner
        self._interval = interval
        self._clock = clock
        self._state: dict[str, object] = {}
        self._written: dict[str, object] = {}
        self._written_at: float | None = None

    @property
    def phase(self) -> object:
        return self._state.get("phase")

    def due(self) -> bool:
        """Whether a write now keeps to the interval; lets a caller skip computing a costly value."""
        return self._written_at is None or self._clock() - self._written_at >= self._interval

    def __call__(self, *, force: bool = False, **values: object) -> None:
        self._runner.check()
        new_phase = "phase" in values and values["phase"] != self.phase
        self._state.update(values)
        if self._state == self._written or not (force or new_phase or self.due()):
            return
        with self._factory() as session:
            session.execute(
                update(Analysis)
                .where(Analysis.key == self._key)
                .values(status=AnalysisStatus.running, updated_at=utcnow(), **self._state)
            )
            session.commit()
        self._written, self._written_at = dict(self._state), self._clock()


def run_analysis(key: str, services: Services) -> None:
    """Entry point for the job runner. Never raises: failures are stored on the row."""
    progress = Progress(services.session_factory, key, services.runner, interval=services.progress_interval)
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
    progress(progress=2, step="Listing videos", phase="videos")

    api = services.youtube_api()
    report = CollectionReport(channel_id=channel.id)
    excluded = frozenset(analysis.excluded_video_ids or ())
    periods_by_label = {label: r.to_period() for label, r in ranges.items()}
    videos = sync_and_select(session, api, channel, periods_by_label, services.settings, report, excluded=excluded)
    selected_ids = [v.id for v in videos]

    def on_collect(step: str, done: int, total: int) -> None:
        if step != "fetching_comments" or not total:
            return
        values: dict[str, object] = {
            "progress": 5 + 45 * done // total,
            "step": f"Fetching comments ({done} of {total} videos)",
            "phase": "comments",
            "videos_done": done,
            "videos_total": total,
        }
        if progress.phase != "comments" or progress.due():  # the COUNT only when it will be written
            values["comments_found"] = _count_comments(session, selected_ids)
        progress(**values)

    sync_comments(session, api, videos, services.settings, utcnow(), report, on_collect)
    periods = _gather(session, report, ranges)
    _check_something_to_analyze(periods, report)

    all_comments = [c for data in periods.values() for c in data.comments]
    total_comments = len(all_comments)
    texts = _texts(session, [c.id for c in all_comments])
    labels = stored_labels(session, list(texts), services.labeler.version)
    missing = [CommentText(i, texts[i]) for i in texts if i not in labels]
    progress(
        progress=50,
        step="Reading the mood of each comment",
        phase="mood",
        comments_found=total_comments,
        comments_labeled=0,
        comments_to_label=len(missing),
    )
    if missing:
        if services.labeler.warm_up is not None:
            progress(step="Loading the sentiment model", force=True)
            services.labeler.warm_up()

        def on_label(done: int, total: int) -> None:
            progress(
                progress=50 + 40 * done // max(total, 1),
                step=f"Analyzing sentiment ({done:,} of {total:,} new comments)",
                comments_labeled=done,
            )

        labels.update(label_missing(session, missing, services.labeler, on_progress=on_label))

    for data in periods.values():
        data.comments = [CommentFacts(c.id, c.video_id, labels[c.id].label, c.like_count) for c in data.comments]

    progress(progress=92, step="Finding keywords", phase="keywords")
    for data in periods.values():
        data.keywords = extract_keywords(
            [CommentText(c.id, texts[c.id]) for c in data.comments],
            min_mentions=services.keyword_min_mentions,
            top_n=services.keywords_per_period,
        )

    progress(progress=96, step="Saving results", force=True)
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
