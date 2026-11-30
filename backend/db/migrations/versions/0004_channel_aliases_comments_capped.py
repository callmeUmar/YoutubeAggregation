"""Add channel_aliases and videos.comments_capped.

Revision ID: 0004_channel_aliases_comments_capped
Revises: 0003_comments_author_name
Create Date: 2026-11-30

- channel_aliases: handle/username -> channel ID, so repeated requests (and
  requests over the quota limit) resolve without an API call. Backfilled from
  the handles already stored on channels.
- videos.comments_capped: the per-video thread cap was hit, so stored comments
  are incomplete. Existing rows default to false (not recorded before).
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_channel_aliases_comments_capped"
down_revision = "0003_comments_author_name"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "channel_aliases",
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("value", sa.String(100), nullable=False),
        sa.Column("channel_id", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("kind", "value", name="pk_channel_aliases"),
        sa.ForeignKeyConstraint(
            ["channel_id"], ["channels.id"], name="fk_channel_aliases_channel_id_channels", ondelete="CASCADE"
        ),
        sa.CheckConstraint("kind IN ('handle', 'username')", name=op.f("ck_channel_aliases_kind")),
    )
    op.create_index("ix_channel_aliases_channel_id", "channel_aliases", ["channel_id"])
    op.execute(
        "INSERT INTO channel_aliases (kind, value, channel_id, updated_at)"
        " SELECT 'handle', handle, id, updated_at FROM channels WHERE handle IS NOT NULL"
    )
    op.add_column("videos", sa.Column("comments_capped", sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade() -> None:
    op.drop_column("videos", "comments_capped")  # plain DROP COLUMN; no table rebuild
    op.drop_index("ix_channel_aliases_channel_id", table_name="channel_aliases")
    op.drop_table("channel_aliases")
