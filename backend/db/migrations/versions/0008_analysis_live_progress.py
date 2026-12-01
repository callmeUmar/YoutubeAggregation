"""Add analyses.videos_done, videos_total, comments_labeled and comments_to_label.

Revision ID: 0008_analysis_live_progress
Revises: 0007_analysis_phase_exclusions
Create Date: 2026-12-01

Live progress for the analyzing screen. While reading comments: videos done
out of those selected. While reading the mood: comments labeled out of those
that need the model. Together with phase, comments_found and updated_at they
make the job's `progress` object.

Added the same way as 0007: nullable columns with plain ADD COLUMN and an
inline, named CHECK each. There is no table rebuild, because
analysis_comments references analyses with ON DELETE CASCADE (see env.py).
"""

from alembic import op

revision = "0008_analysis_live_progress"
down_revision = "0007_analysis_phase_exclusions"
branch_labels = None
depends_on = None

COLUMNS = ("videos_done", "videos_total", "comments_labeled", "comments_to_label")


def upgrade() -> None:
    for column in COLUMNS:
        op.execute(
            f"ALTER TABLE analyses ADD COLUMN {column} INTEGER"
            f" CONSTRAINT ck_analyses_{column}_non_negative CHECK ({column} >= 0)"
        )


def downgrade() -> None:
    # Plain DROP COLUMN, no rebuild. Allowed on SQLite: each CHECK belongs to its own column.
    for column in reversed(COLUMNS):
        op.drop_column("analyses", column)
