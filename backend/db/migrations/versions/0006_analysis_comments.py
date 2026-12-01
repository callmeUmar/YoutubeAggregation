"""Add analysis_comments: the comments (with period and label) behind a finished analysis.

Revision ID: 0006_analysis_comments
Revises: 0005_comment_labels
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_analysis_comments"
down_revision = "0005_comment_labels"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analysis_comments",
        sa.Column("analysis_key", sa.String(64), nullable=False),
        sa.Column("comment_id", sa.String(128), nullable=False),
        sa.Column("period", sa.String(1), nullable=False),
        sa.Column("sentiment", sa.String(16), nullable=False),
        sa.PrimaryKeyConstraint("analysis_key", "comment_id", name="pk_analysis_comments"),
        sa.ForeignKeyConstraint(
            ["analysis_key"], ["analyses.key"], name="fk_analysis_comments_analysis_key_analyses", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["comment_id"], ["comments.id"], name="fk_analysis_comments_comment_id_comments", ondelete="CASCADE"
        ),
        sa.CheckConstraint("period IN ('A', 'B')", name=op.f("ck_analysis_comments_period")),
        sa.CheckConstraint(
            "sentiment IN ('praise', 'neutral', 'criticism')", name=op.f("ck_analysis_comments_sentiment")
        ),
    )
    op.create_index(
        "ix_analysis_comments_key_period_sentiment", "analysis_comments", ["analysis_key", "period", "sentiment"]
    )


def downgrade() -> None:
    op.drop_index("ix_analysis_comments_key_period_sentiment", table_name="analysis_comments")
    op.drop_table("analysis_comments")
