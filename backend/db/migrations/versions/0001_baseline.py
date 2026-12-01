"""Baseline: the schema created by Stage 1, before migrations existed.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-29

Matches a Stage 1 `create_all` database exactly: same tables, columns,
constraint names and indexes. Existing Stage 1 databases are NOT upgraded
with this revision. They are marked with `alembic stamp 0001_baseline` and
then upgraded from there.

CHECK constraint names are wrapped in `op.f()`: they are already final, and
without it Alembic applies the `ck_%(table_name)s_%(constraint_name)s`
convention from `Base.metadata` a second time (`ck_analyses_ck_analyses_...`).
"""

import sqlalchemy as sa
from alembic import op

revision = "0001_baseline"
down_revision = None
branch_labels = None
depends_on = None

ANALYSIS_STATUSES = "'queued', 'running', 'done', 'error'"
ANALYSIS_ERROR_CODES = (
    "'channel_not_found', 'no_videos_in_range', 'comments_disabled_all', 'quota_exhausted', 'rate_limited', 'internal'"
)


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "channels",
        sa.Column("id", sa.String(64), nullable=False),
        sa.Column("handle", sa.String(100), nullable=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("uploads_playlist_id", sa.String(64), nullable=False),
        sa.Column("last_refreshed_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_channels"),
        sa.UniqueConstraint("handle", name="uq_channels_handle"),
    )
    op.create_table(
        "videos",
        sa.Column("id", sa.String(32), nullable=False),
        sa.Column("channel_id", sa.String(64), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("comment_count", sa.Integer(), nullable=True),
        sa.Column("skip_reason", sa.String(64), nullable=True),
        sa.Column("comments_fetched_at", sa.DateTime(timezone=True), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("id", name="pk_videos"),
        sa.ForeignKeyConstraint(
            ["channel_id"], ["channels.id"], name="fk_videos_channel_id_channels", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_videos_channel_published", "videos", ["channel_id", "published_at"])
    op.create_table(
        "comments",
        sa.Column("id", sa.String(128), nullable=False),
        sa.Column("video_id", sa.String(32), nullable=False),
        sa.Column("parent_id", sa.String(128), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("like_count", sa.Integer(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_comments"),
        sa.CheckConstraint("like_count >= 0", name=op.f("ck_comments_like_count_non_negative")),
        sa.ForeignKeyConstraint(["video_id"], ["videos.id"], name="fk_comments_video_id_videos", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["parent_id"], ["comments.id"], name="fk_comments_parent_id_comments", ondelete="CASCADE"
        ),
    )
    op.create_index("ix_comments_video_published", "comments", ["video_id", "published_at"])
    op.create_index("ix_comments_parent_id", "comments", ["parent_id"])
    op.create_table(
        "analyses",
        sa.Column("key", sa.String(64), nullable=False),
        sa.Column("channel_id", sa.String(64), nullable=False),
        sa.Column("period_a_from", sa.Date(), nullable=False),
        sa.Column("period_a_to", sa.Date(), nullable=False),
        sa.Column("period_b_from", sa.Date(), nullable=False),
        sa.Column("period_b_to", sa.Date(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("step", sa.String(64), nullable=True),
        sa.Column("error_code", sa.String(32), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=True),
        *_timestamps(),
        sa.PrimaryKeyConstraint("key", name="pk_analyses"),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name=op.f("ck_analyses_progress_range")),
        sa.CheckConstraint("period_a_from <= period_a_to", name=op.f("ck_analyses_period_a_order")),
        sa.CheckConstraint("period_b_from <= period_b_to", name=op.f("ck_analyses_period_b_order")),
        sa.ForeignKeyConstraint(
            ["channel_id"], ["channels.id"], name="fk_analyses_channel_id_channels", ondelete="CASCADE"
        ),
        sa.CheckConstraint(f"status IN ({ANALYSIS_STATUSES})", name=op.f("ck_analyses_analysis_status")),
        sa.CheckConstraint(f"error_code IN ({ANALYSIS_ERROR_CODES})", name=op.f("ck_analyses_analysis_error_code")),
    )
    op.create_index("ix_analyses_channel_id", "analyses", ["channel_id"])
    op.create_table(
        "quota_usage",
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("units", sa.Integer(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("day", name="pk_quota_usage"),
        sa.CheckConstraint("units >= 0", name=op.f("ck_quota_usage_units_non_negative")),
    )


def downgrade() -> None:
    op.drop_table("quota_usage")
    op.drop_index("ix_analyses_channel_id", table_name="analyses")
    op.drop_table("analyses")
    op.drop_index("ix_comments_parent_id", table_name="comments")
    op.drop_index("ix_comments_video_published", table_name="comments")
    op.drop_table("comments")
    op.drop_index("ix_videos_channel_published", table_name="videos")
    op.drop_table("videos")
    op.drop_table("channels")
