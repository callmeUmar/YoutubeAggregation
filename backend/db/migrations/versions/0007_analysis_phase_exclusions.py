"""Add analyses.phase, comments_found and excluded_video_ids.

Revision ID: 0007_analysis_phase_exclusions
Revises: 0006_analysis_comments
Create Date: 2026-11-30

- phase / comments_found: which part of the job runs, and how many comments
  have been collected, so the UI can tick its checklist and show a live count.
- excluded_video_ids: videos the viewer unticked (JSON list of IDs).

All nullable, added with plain ADD COLUMN (no table rebuild: analysis_comments
references analyses with ON DELETE CASCADE, see env.py). The CHECK
constraints are written inline in ADD COLUMN, which SQLite and Postgres both
accept, so they carry the same names as the models' constraints.
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_analysis_phase_exclusions"
down_revision = "0006_analysis_comments"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE analyses ADD COLUMN phase VARCHAR(16)"
        " CONSTRAINT ck_analyses_phase CHECK (phase IN ('videos', 'comments', 'mood', 'keywords'))"
    )
    op.execute(
        "ALTER TABLE analyses ADD COLUMN comments_found INTEGER"
        " CONSTRAINT ck_analyses_comments_found_non_negative CHECK (comments_found >= 0)"
    )
    op.add_column("analyses", sa.Column("excluded_video_ids", sa.JSON(), nullable=True))


def downgrade() -> None:
    # Plain DROP COLUMN, no rebuild. Allowed on SQLite: each CHECK belongs to its own column.
    op.drop_column("analyses", "excluded_video_ids")
    op.drop_column("analyses", "comments_found")
    op.drop_column("analyses", "phase")
