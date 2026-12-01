"""Turn labeled comments into the dashboard's numbers (an `AnalysisResult`).

Pure functions: no DB, no model. Every number is a count of comments. The
Pydantic models validate the invariants (e.g. commentCount == sentiment sum).
"""

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from backend.analysis.types import KeywordHit, Sentiment
from backend.api.schemas import (
    AnalysisResult,
    ChannelInfo,
    DateRange,
    KeywordStat,
    PeriodId,
    PeriodSummary,
    SentimentCounts,
    TrendBucket,
    TrendGranularity,
)

WEEKLY_MAX_DAYS = 120  # both periods this short or shorter: weekly buckets, else 30-day blocks


@dataclass(frozen=True)
class VideoFacts:
    id: str
    published_at: datetime
    skipped: bool  # e.g. comments disabled
    capped: bool  # comment thread cap hit at some point


@dataclass(frozen=True)
class CommentFacts:
    id: str
    video_id: str
    sentiment: Sentiment
    like_count: int = 0


@dataclass
class PeriodData:
    range: DateRange
    videos: list[VideoFacts]
    comments: list[CommentFacts]  # only comments of videos that weren't skipped
    video_cap_hit: bool
    keywords: list[KeywordHit] = field(default_factory=list)


def granularity_for(ranges: list[DateRange]) -> TrendGranularity:
    return "week" if max(r.days for r in ranges) <= WEEKLY_MAX_DAYS else "month"


def bucket_ranges(period: DateRange, granularity: TrendGranularity) -> list[tuple[date, date]]:
    """Consecutive buckets from the period's start; the last one may be shorter."""
    size = 7 if granularity == "week" else 30
    buckets = []
    start = period.start
    while start <= period.end:
        end = min(start + timedelta(days=size - 1), period.end)
        buckets.append((start, end))
        start = end + timedelta(days=1)
    return buckets


def _counts(sentiments: list[Sentiment]) -> SentimentCounts:
    return SentimentCounts(
        praise=sentiments.count("praise"),
        neutral=sentiments.count("neutral"),
        criticism=sentiments.count("criticism"),
    )


def build_result(
    key: str,
    channel: ChannelInfo,
    generated_at: datetime,
    periods: dict[PeriodId, PeriodData],
    quota_limited: bool,
) -> AnalysisResult:
    granularity = granularity_for([p.range for p in periods.values()])
    summaries: dict[PeriodId, PeriodSummary] = {}
    trend: list[TrendBucket] = []
    keywords: dict[PeriodId, list[KeywordStat]] = {}
    for label in ("A", "B"):
        data = periods[label]
        analyzed = [v for v in data.videos if not v.skipped]
        sentiment_of = {c.id: c.sentiment for c in data.comments}
        summaries[label] = PeriodSummary(
            period=label,
            range=data.range,
            video_count=len(analyzed),
            videos_skipped=len(data.videos) - len(analyzed),
            comment_count=len(data.comments),
            like_count=sum(c.like_count for c in data.comments),
            sentiment=_counts([c.sentiment for c in data.comments]),
            video_cap_hit=data.video_cap_hit,
            comment_cap_hit_videos=sum(v.capped for v in analyzed),
        )
        published = {v.id: v.published_at.date() for v in data.videos}
        for index, (start, end) in enumerate(bucket_ranges(data.range, granularity)):
            in_bucket = [c.sentiment for c in data.comments if start <= published[c.video_id] <= end]
            trend.append(
                TrendBucket(
                    period=label,
                    index=index,
                    start=start,
                    end=end,
                    video_count=sum(start <= v.published_at.date() <= end for v in analyzed),
                    comment_count=len(in_bucket),
                    sentiment=_counts(in_bucket),
                )
            )
        keywords[label] = [
            KeywordStat(term=k.term, count=k.count, sentiment=_counts([sentiment_of[i] for i in k.comment_ids]))
            for k in data.keywords
        ]
    return AnalysisResult(
        key=key,
        source="youtube",
        channel=channel,
        group_by="videoPublishedAt",
        generated_at=generated_at,
        granularity=granularity,
        periods=summaries,
        trend=trend,
        keywords=keywords,
        quota_limited=quota_limited,
    )
