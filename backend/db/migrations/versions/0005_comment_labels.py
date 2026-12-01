"""Add comment_labels: one sentiment label per comment per model version.

Revision ID: 0005_comment_labels
Revises: 0004_channel_aliases_comments_capped
Create Date: 2026-11-30
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_comment_labels"
down_revision = "0004_channel_aliases_comments_capped"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "comment_labels",
        sa.Column("comment_id", sa.String(128), nullable=False),
        sa.Column("model_version", sa.String(128), nullable=False),
        sa.Column("label", sa.String(16), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("labeled_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("comment_id", "model_version", name="pk_comment_labels"),
        sa.ForeignKeyConstraint(
            ["comment_id"], ["comments.id"], name="fk_comment_labels_comment_id_comments", ondelete="CASCADE"
        ),
        sa.CheckConstraint("label IN ('praise', 'neutral', 'criticism')", name=op.f("ck_comment_labels_label")),
        sa.CheckConstraint(
            "confidence >= 0 AND confidence <= 1", name=op.f("ck_comment_labels_confidence_range")
        ),
    )


def downgrade() -> None:
    op.drop_table("comment_labels")
