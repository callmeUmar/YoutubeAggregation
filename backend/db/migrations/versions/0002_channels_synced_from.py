"""Add channels.synced_from (Stage 2: how far back the uploads list was synced).

Revision ID: 0002_channels_synced_from
Revises: 0001_baseline
Create Date: 2026-11-29

A database created by Stage 2 code (before migrations existed) already has this
column; after `alembic stamp 0001_baseline` the add is skipped for it.
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_channels_synced_from"
down_revision = "0001_baseline"
branch_labels = None
depends_on = None


def upgrade() -> None:
    existing = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("channels")}
    if "synced_from" not in existing:
        op.add_column("channels", sa.Column("synced_from", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("channels", "synced_from")  # plain DROP COLUMN; no table rebuild
