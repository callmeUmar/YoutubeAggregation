"""Add comments.author_name (YouTube authorDisplayName, shown as evidence).

Revision ID: 0003_comments_author_name
Revises: 0002_channels_synced_from
Create Date: 2026-11-29

Nullable: comments stored before this revision have no author until their
video's comments are re-fetched.
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_comments_author_name"
down_revision = "0002_channels_synced_from"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("comments", sa.Column("author_name", sa.String(255), nullable=True))


def downgrade() -> None:
    op.drop_column("comments", "author_name")  # plain DROP COLUMN; no table rebuild
