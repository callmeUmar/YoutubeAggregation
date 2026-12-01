"""Pydantic request/response models: the HTTP contract with the frontend.

JSON field names are camelCase. These models mirror
`frontend/src/api/types.ts` and `frontend/docs/api-contract.md`; change all
three together (`tests/test_contract.py` checks the parts that can drift).

Invariants the dashboard relies on are validated here, not just documented:
every `commentCount` equals the sum of its sentiment counts, so each number
on screen traces back to a count of real comments.
"""

import enum
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from pydantic.alias_generators import to_camel

from backend.db.models import AnalysisStatus
from backend.db.types import utcnow
from backend.periods import Period

Sentiment = Literal["praise", "neutral", "criticism"]
PeriodId = Literal["A", "B"]
# Only video publish date is supported. "commentPublishedAt" is reserved: the
# collector selects videos by publish date, so grouping by comment date would
# need a different collection strategy.
GroupBy = Literal["videoPublishedAt"]
DataSource = Literal["youtube", "demo"]
TrendGranularity = Literal["week", "month"]
# Which part of the job is running (or ran last): finding videos, reading their
# comments, labeling the mood, finding keywords. None while queued.
Phase = Literal["videos", "comments", "mood", "keywords"]

NonNegative = Annotated[int, Field(ge=0)]

# Request rules (the frontend enforces the same ones; see src/lib/validation.ts).
EARLIEST_DATE = date(2005, 4, 23)  # YouTube launched; no channel has older videos
MAX_PERIOD_DAYS = 366
MAX_EXCLUDED_VIDEOS = 100  # two periods of at most MAX_VIDEOS_PER_PERIOD (50) each


class ApiModel(BaseModel):
    """Base for every API model: snake_case in Python, camelCase on the wire."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class HealthResponse(ApiModel):
    ok: bool
    quota_used_today: int


# --------------------------------------------------------------------------- #
# Shared pieces
# --------------------------------------------------------------------------- #


class DateRange(ApiModel):
    """Inclusive range of whole UTC calendar days, `YYYY-MM-DD` on the wire."""

    start: date
    end: date

    @model_validator(mode="after")
    def _check_order(self) -> "DateRange":
        if self.start > self.end:
            raise ValueError("start must be on or before end")
        return self

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def overlaps(self, other: "DateRange") -> bool:
        return self.start <= other.end and other.start <= self.end

    def to_period(self) -> Period:
        return Period(start=self.start, end=self.end)


class SentimentCounts(ApiModel):
    praise: NonNegative
    neutral: NonNegative
    criticism: NonNegative

    @property
    def total(self) -> int:
        return self.praise + self.neutral + self.criticism


def _check_total(count: int, sentiment: SentimentCounts, what: str) -> None:
    if count != sentiment.total:
        raise ValueError(f"{what} ({count}) must equal praise + neutral + criticism ({sentiment.total})")


# --------------------------------------------------------------------------- #
# POST /analyses
# --------------------------------------------------------------------------- #


def check_periods(period_a: DateRange, period_b: DateRange) -> None:
    """The request rules for a pair of periods (shared by POST /analyses and GET /videos)."""
    # The viewer picks "today" in their own time zone, which can be one day
    # ahead of UTC (up to UTC+14). Allow that day; reject anything later.
    latest = utcnow().date() + timedelta(days=1)
    for name, period in (("periodA", period_a), ("periodB", period_b)):
        if period.start < EARLIEST_DATE:
            raise ValueError(f"{name} starts before YouTube launched ({EARLIEST_DATE.isoformat()})")
        if period.end > latest:
            raise ValueError(f"{name} ends in the future")
        if period.days > MAX_PERIOD_DAYS:
            raise ValueError(f"{name} is longer than {MAX_PERIOD_DAYS} days")
    if period_a.overlaps(period_b):
        raise ValueError("periodA and periodB overlap")


ChannelInput = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
VideoId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class AnalysisRequest(ApiModel):
    """Body of `POST /analyses`."""

    # `UC…` ID, `@handle`, bare handle, or a youtube.com /channel/, /@ or /user/ URL.
    # Resolved (and rejected with INVALID_CHANNEL) by the route, not here.
    channel: ChannelInput
    period_a: DateRange
    period_b: DateRange
    group_by: GroupBy = "videoPublishedAt"
    # Videos from GET /videos that the viewer unticked. Stored sorted and without
    # duplicates; part of the analysis key, so each selection is cached separately.
    excluded_video_ids: Annotated[list[VideoId], Field(max_length=MAX_EXCLUDED_VIDEOS)] = []

    @model_validator(mode="after")
    def _check(self) -> "AnalysisRequest":
        check_periods(self.period_a, self.period_b)
        self.excluded_video_ids = sorted(set(self.excluded_video_ids))
        return self


# --------------------------------------------------------------------------- #
# GET /videos: the videos an analysis of these periods would use
# --------------------------------------------------------------------------- #


class VideoQuery(ApiModel):
    """Query of `GET /videos`: a channel and two periods, like POST /analyses."""

    channel: ChannelInput
    a_start: date
    a_end: date
    b_start: date
    b_end: date

    @model_validator(mode="after")
    def _check(self) -> "VideoQuery":
        check_periods(self.period_a, self.period_b)
        return self

    @property
    def period_a(self) -> DateRange:
        return DateRange(start=self.a_start, end=self.a_end)

    @property
    def period_b(self) -> DateRange:
        return DateRange(start=self.b_start, end=self.b_end)


class VideoSummary(ApiModel):
    """One video in a period: the newest MAX_VIDEOS_PER_PERIOD per period, as the analysis selects them."""

    id: str
    title: str
    published_at: datetime
    thumbnail_url: str  # https://i.ytimg.com/vi/{id}/mqdefault.jpg
    period: PeriodId


# --------------------------------------------------------------------------- #
# GET /analyses/{key}: the job and its result
# --------------------------------------------------------------------------- #


class ChannelInfo(ApiModel):
    id: str  # "UC…"
    handle: str | None  # "@lowercase", or None if the channel has no handle stored
    title: str
    url: str


class PeriodSummary(ApiModel):
    period: PeriodId
    range: DateRange
    video_count: NonNegative  # videos whose comments were analyzed
    videos_skipped: NonNegative  # selected videos with no usable comments (e.g. comments disabled)
    comment_count: NonNegative  # == sentiment.total
    like_count: NonNegative  # sum of likes on those comments (likes per comment = likeCount / commentCount)
    sentiment: SentimentCounts
    # Coverage: the UI must not imply full coverage when either is set.
    video_cap_hit: bool  # more videos than MAX_VIDEOS_PER_PERIOD; only the newest were used
    comment_cap_hit_videos: NonNegative  # videos where only the newest MAX_THREADS_PER_VIDEO threads were used

    @model_validator(mode="after")
    def _check(self) -> "PeriodSummary":
        _check_total(self.comment_count, self.sentiment, "commentCount")
        return self


class TrendBucket(ApiModel):
    """One time bucket inside a period, by video publish date."""

    period: PeriodId
    index: NonNegative  # 0-based position inside its period, so periods can be overlaid
    start: date
    end: date
    video_count: NonNegative
    comment_count: NonNegative
    sentiment: SentimentCounts

    @model_validator(mode="after")
    def _check(self) -> "TrendBucket":
        if self.start > self.end:
            raise ValueError("bucket start must be on or before end")
        _check_total(self.comment_count, self.sentiment, "commentCount")
        return self


class KeywordStat(ApiModel):
    term: Annotated[str, StringConstraints(min_length=1)]
    # Number of *comments* in the period that mention the term (not occurrences),
    # so it equals the evidence list's `total` for that keyword.
    count: NonNegative
    sentiment: SentimentCounts

    @model_validator(mode="after")
    def _check(self) -> "KeywordStat":
        _check_total(self.count, self.sentiment, "count")
        return self


class AnalysisResult(ApiModel):
    key: str
    source: DataSource = "youtube"
    channel: ChannelInfo
    group_by: GroupBy
    generated_at: datetime
    granularity: TrendGranularity
    periods: dict[PeriodId, PeriodSummary]
    trend: list[TrendBucket]  # ordered by period, then index
    keywords: dict[PeriodId, list[KeywordStat]]  # highest count first
    # The quota soft limit was reached while collecting: some comments may be
    # missing or older than the usual refresh window.
    quota_limited: bool

    @model_validator(mode="after")
    def _check(self) -> "AnalysisResult":
        for field, mapping in (("periods", self.periods), ("keywords", self.keywords)):
            if set(mapping) != {"A", "B"}:
                raise ValueError(f"{field} must have exactly the keys A and B")
        for label, summary in self.periods.items():
            if summary.period != label:
                raise ValueError(f"periods.{label}.period must be {label!r}")
        return self


class ApiErrorCode(str, enum.Enum):
    """`error.code` on the wire. How internal errors map to these, and the HTTP
    status of each, lives in `backend.api.errors`.

    The frontend shows dedicated messages for INVALID_CHANNEL,
    COMMENTS_UNAVAILABLE and QUOTA_EXHAUSTED, and a generic "try again" for the
    rest. New codes are therefore safe to add.
    """

    INVALID_CHANNEL = "INVALID_CHANNEL"
    COMMENTS_UNAVAILABLE = "COMMENTS_UNAVAILABLE"
    QUOTA_EXHAUSTED = "QUOTA_EXHAUSTED"
    RATE_LIMITED = "RATE_LIMITED"
    INVALID_REQUEST = "INVALID_REQUEST"
    NOT_FOUND = "NOT_FOUND"
    INTERNAL = "INTERNAL"


class ApiErrorBody(ApiModel):
    code: ApiErrorCode
    message: str
    retry_at: datetime | None = None  # when retrying should work (quota reset), UTC


class ErrorResponse(ApiModel):
    """Body of every non-2xx response."""

    error: ApiErrorBody


class AnalysisProgress(ApiModel):
    """Live progress of a job: the phase running now (or reached last) and its counts so far.

    Each count is None until the phase that sets it starts, then keeps its last value.
    The job writes this at most every ~2 seconds (at once on a new phase), never per comment.
    """

    phase: Phase
    videos_done: NonNegative | None  # comments phase: videos whose comments are read...
    videos_total: NonNegative | None  # ...of the videos selected (known from the comments phase on)
    comments_found: NonNegative | None  # comments collected so far (live while reading comments)
    comments_labeled: NonNegative | None  # mood phase: comments labeled so far...
    comments_to_label: NonNegative | None  # ...of those that need the model (already-labeled ones are skipped)
    updated_at: datetime  # when the job last reported progress (UTC)


class AnalysisJob(ApiModel):
    """Response of `POST /analyses` and `GET /analyses/{key}`."""

    key: str
    status: AnalysisStatus
    step: str | None  # human-readable, e.g. "Fetching comments (12 of 40 videos)"
    progress: AnalysisProgress | None  # None while queued
    error: ApiErrorBody | None = None  # set iff status == "error"
    result: AnalysisResult | None = None  # set iff status == "done"

    @model_validator(mode="after")
    def _check(self) -> "AnalysisJob":
        if (self.status is AnalysisStatus.done) != (self.result is not None):
            raise ValueError("result must be set exactly when status is 'done'")
        if (self.status is AnalysisStatus.error) != (self.error is not None):
            raise ValueError("error must be set exactly when status is 'error'")
        return self


# --------------------------------------------------------------------------- #
# GET /analyses/{key}/comments: evidence
# --------------------------------------------------------------------------- #


class CommentQuery(ApiModel):
    """Query parameters. Every one is optional and narrows the set."""

    period: PeriodId | None = None
    sentiment: Sentiment | None = None
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)] | None = None
    video_published_from: date | None = None  # trend bucket, inclusive
    video_published_to: date | None = None  # trend bucket, inclusive
    cursor: str | None = None  # opaque, from the previous page's nextCursor
    limit: Annotated[int, Field(ge=1, le=100)] = 20


class VideoRef(ApiModel):
    id: str
    title: str
    published_at: datetime
    url: str


class CommentEvidence(ApiModel):
    id: str
    text: str  # plain text (YouTube textOriginal), never HTML
    author_name: str | None  # None for comments stored before author names were collected
    like_count: NonNegative
    published_at: datetime
    sentiment: Sentiment
    period: PeriodId
    is_reply: bool
    video: VideoRef
    url: str  # the comment on YouTube


class CommentPage(ApiModel):
    items: list[CommentEvidence]
    total: NonNegative  # matches across all pages; equals the count shown on the dashboard
    next_cursor: str | None  # None on the last page


# --------------------------------------------------------------------------- #
# URLs
# --------------------------------------------------------------------------- #


def channel_url(channel_id: str, handle: str | None) -> str:
    return f"https://www.youtube.com/@{handle}" if handle else f"https://www.youtube.com/channel/{channel_id}"


def thumbnail_url(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/mqdefault.jpg"


def video_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def comment_url(video_id: str, comment_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}&lc={comment_id}"


def channel_info(channel_id: str, handle: str | None, title: str) -> ChannelInfo:
    """`handle` as stored (lowercase, no "@") -> the wire shape ("@handle")."""
    return ChannelInfo(
        id=channel_id, handle=f"@{handle}" if handle else None, title=title, url=channel_url(channel_id, handle)
    )
