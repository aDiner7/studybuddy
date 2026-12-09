"""An index the retention sweep leans on (G6 data safety).

`retention.sweep_snapshots` keeps each student's latest cache snapshot
(DISTINCT ON (student_id) ORDER BY fetched_at DESC) and deletes the older
ones. This index serves both that per-student ordering and the age cutoff.

`sweep_extension_files` looks each student's latest `extension_sync` row up
by (student_id, endpoint), which the existing UNIQUE (student_id, endpoint,
canvas_id) already covers, so it needs no new index.

Additive only: no table, policy or grant changes.

Revision ID: 0144
Revises: 0143
"""
from alembic import op

revision = "0144"
down_revision = "0143"

UP = """
CREATE INDEX IF NOT EXISTS canvas_snapshots_student_fetched
    ON canvas_snapshots (student_id, fetched_at DESC);
"""

DOWN = """
DROP INDEX IF EXISTS canvas_snapshots_student_fetched;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
