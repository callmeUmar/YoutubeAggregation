"""SQLAlchemy ORM models.

Schema rules:
- Primary keys for YouTube entities are YouTube's own string IDs, so refreshes
  can upsert without extra lookups.
- Every timestamp is a timezone-aware UTC datetime (see `UTCDateTime`).
- Only portable types are used (VARCHAR, TEXT, INTEGER, DATE, JSON), so the
  same schema runs on SQLite (dev) and Postgres.
"""

from __future__ import annotations

import enum
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from backend.db.base import Base
from backend.db.types import UTCDateTime, utcnow


class AnalysisStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    done = "done"
    error = "error"


class ErrorCode(str, enum.Enum):
    """Fixed, client-visible error codes (see Stage 4)."""

    channel_not_found = "channel_not_found"
    no_videos_in_range = "no_videos_in_range"
    comments_disabled_all = "comments_disabled_all"
    quota_exhausted = "quota_exhausted"
    rate_limited = "rate_limited"
    internal = "internal"


def _enum_column(enum_cls: type[enum.Enum], name: str) -> Enum:
    """Portable enum: VARCHAR + CHECK constraint, storing the enum *values*."""
    return Enum(
        enum_cls,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=32,
        values_callable=lambda e: [m.value for m in e],
    )


class Channel(Base):
    __tablename__ = "channels"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # "UC..."
    handle: Mapped[str | None] = mapped_column(String(100), unique=True)  # lowercase, no "@"
    title: Mapped[str] = mapped_column(String(255))
    uploads_playlist_id: Mapped[str] = mapped_column(String(64))
    # When the uploads list was last synced, and how far back that sync reached.
    # A request needing videos older than `synced_from` must sync even within 24 h.
    last_refreshed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    synced_from: Mapped[datetime | None] = mapped_column(UTCDateTime())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    videos: Mapped[list[Video]] = relationship(back_populates="channel", cascade="all, delete-orphan")


class ChannelAlias(Base):
    """A handle or legacy username that resolved to a channel.

    Lets a repeated request (even one over the quota limit) resolve without an
    API call, including handles that differ from the channel's current one.
    """

    __tablename__ = "channel_aliases"
    __table_args__ = (CheckConstraint("kind IN ('handle', 'username')", name="kind"),)

    kind: Mapped[str] = mapped_column(String(16), primary_key=True)  # "handle" | "username"
    value: Mapped[str] = mapped_column(String(100), primary_key=True)  # lowercase, no "@"
    channel_id: Mapped[str] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Video(Base):
    __tablename__ = "videos"
    __table_args__ = (Index("ix_videos_channel_published", "channel_id", "published_at"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    channel_id: Mapped[str] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(255))
    published_at: Mapped[datetime] = mapped_column(UTCDateTime())
    comment_count: Mapped[int | None] = mapped_column(Integer)
    # NULL = comments fetched normally; otherwise why the video was skipped
    # (e.g. "comments_disabled"). A skipped video never fails the whole request.
    skip_reason: Mapped[str | None] = mapped_column(String(64))
    comments_fetched_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    # A pass stopped at MAX_THREADS_PER_VIDEO: older threads were never stored.
    # Sticky, because incremental passes never go back for them.
    comments_capped: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    channel: Mapped[Channel] = relationship(back_populates="videos")
    comments: Mapped[list[Comment]] = relationship(back_populates="video", cascade="all, delete-orphan")


class Comment(Base):
    """A top-level comment (parent_id is NULL) or a reply (parent_id set).

    Grouping by date can use either `Comment.published_at` (when the comment was
    written) or `Video.published_at` (when its video was published) via join.
    """

    __tablename__ = "comments"
    __table_args__ = (
        Index("ix_comments_video_published", "video_id", "published_at"),
        Index("ix_comments_parent_id", "parent_id"),
        CheckConstraint("like_count >= 0", name="like_count_non_negative"),
    )

    id: Mapped[str] = mapped_column(String(128), primary_key=True)
    video_id: Mapped[str] = mapped_column(ForeignKey("videos.id", ondelete="CASCADE"))
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(Text)
    author_name: Mapped[str | None] = mapped_column(String(255))  # YouTube authorDisplayName
    like_count: Mapped[int] = mapped_column(Integer, default=0)
    published_at: Mapped[datetime] = mapped_column(UTCDateTime())
    fetched_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    video: Mapped[Video] = relationship(back_populates="comments")
    parent: Mapped[Comment | None] = relationship(back_populates="replies", remote_side="Comment.id")
    replies: Mapped[list[Comment]] = relationship(back_populates="parent", cascade="all, delete-orphan")

    @property
    def is_reply(self) -> bool:
        return self.parent_id is not None


class CommentLabel(Base):
    """A comment's sentiment label under one model version (see backend.analysis.sentiment).

    Labels are reused by every analysis that includes the comment; only comments
    without a label for the current version are sent to the model.
    """

    __tablename__ = "comment_labels"
    __table_args__ = (
        CheckConstraint("label IN ('praise', 'neutral', 'criticism')", name="label"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )

    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"), primary_key=True)
    model_version: Mapped[str] = mapped_column(String(128), primary_key=True)
    label: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float] = mapped_column(Float)
    labeled_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Analysis(Base):
    """One comparison request. `key` is a deterministic hash of channel + periods."""

    __tablename__ = "analyses"
    __table_args__ = (
        CheckConstraint("progress >= 0 AND progress <= 100", name="progress_range"),
        CheckConstraint("period_a_from <= period_a_to", name="period_a_order"),
        CheckConstraint("period_b_from <= period_b_to", name="period_b_order"),
        CheckConstraint("phase IN ('videos', 'comments', 'mood', 'keywords')", name="phase"),
        CheckConstraint("comments_found >= 0", name="comments_found_non_negative"),
        CheckConstraint("videos_done >= 0", name="videos_done_non_negative"),
        CheckConstraint("videos_total >= 0", name="videos_total_non_negative"),
        CheckConstraint("comments_labeled >= 0", name="comments_labeled_non_negative"),
        CheckConstraint("comments_to_label >= 0", name="comments_to_label_non_negative"),
    )

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    channel_id: Mapped[str] = mapped_column(ForeignKey("channels.id", ondelete="CASCADE"), index=True)
    period_a_from: Mapped[date] = mapped_column(Date)
    period_a_to: Mapped[date] = mapped_column(Date)
    period_b_from: Mapped[date] = mapped_column(Date)
    period_b_to: Mapped[date] = mapped_column(Date)

    status: Mapped[AnalysisStatus] = mapped_column(
        _enum_column(AnalysisStatus, "analysis_status"), default=AnalysisStatus.queued
    )
    progress: Mapped[int] = mapped_column(Integer, default=0)  # 0..100
    step: Mapped[str | None] = mapped_column(String(64))
    # The job part running now, or reached last: videos | comments | mood | keywords.
    phase: Mapped[str | None] = mapped_column(String(16))
    comments_found: Mapped[int | None] = mapped_column(Integer)  # comments collected so far
    # Live progress, with phase, comments_found and updated_at (the job's `progress` object).
    # NULL until the phase that sets them; then they keep their last value.
    videos_done: Mapped[int | None] = mapped_column(Integer)  # comments phase: videos read so far...
    videos_total: Mapped[int | None] = mapped_column(Integer)  # ...of the videos selected
    comments_labeled: Mapped[int | None] = mapped_column(Integer)  # mood phase: labeled so far...
    comments_to_label: Mapped[int | None] = mapped_column(Integer)  # ...of those that need the model
    # Videos the viewer unticked (sorted IDs); part of `key`. NULL = none excluded.
    excluded_video_ids: Mapped[list[str] | None] = mapped_column(JSON)
    error_code: Mapped[ErrorCode | None] = mapped_column(_enum_column(ErrorCode, "analysis_error_code"))
    error_message: Mapped[str | None] = mapped_column(Text)
    result_json: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class AnalysisComment(Base):
    """A comment counted by a finished analysis, with the period and label it was counted under.

    Frozen when the analysis finishes, so the evidence endpoint lists exactly
    the comments behind the dashboard's numbers, even if newer comments are
    fetched later or the model is upgraded.
    """

    __tablename__ = "analysis_comments"
    __table_args__ = (
        CheckConstraint("period IN ('A', 'B')", name="period"),
        CheckConstraint("sentiment IN ('praise', 'neutral', 'criticism')", name="sentiment"),
        Index("ix_analysis_comments_key_period_sentiment", "analysis_key", "period", "sentiment"),
    )

    analysis_key: Mapped[str] = mapped_column(ForeignKey("analyses.key", ondelete="CASCADE"), primary_key=True)
    comment_id: Mapped[str] = mapped_column(ForeignKey("comments.id", ondelete="CASCADE"), primary_key=True)
    period: Mapped[str] = mapped_column(String(1))
    sentiment: Mapped[str] = mapped_column(String(16))


class QuotaUsage(Base):
    """YouTube API units spent per quota day (calendar day in Pacific time)."""

    __tablename__ = "quota_usage"
    __table_args__ = (CheckConstraint("units >= 0", name="units_non_negative"),)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    units: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)
