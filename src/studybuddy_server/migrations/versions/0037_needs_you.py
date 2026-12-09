"""An item the agent could not do is parked, not re-staged nightly
(decision 2026-09-16).

The trial's first run staged two Bloomberg homeworks at the student's
Claude, which needs a terminal login and screenshots only the student has,
and would have staged them again every night. `report_run` now parks an
item the agent names as skipped: status `needs_you`, the agent's reason
beside it, out of the queue and on the Due tab as waiting on the student.
StudyBuddy never infers this from the prompt; the agent that read the item says
so, the way the local build's drafting session writes `Needs you`.

Revision ID: 0037
Revises: 0036
"""
from alembic import op

revision = "0037"
down_revision = "0036"

SQL = """
ALTER TABLE work_items DROP CONSTRAINT work_items_status_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_status_check
    CHECK (status IN ('queued', 'claimed', 'done', 'needs_you'));
ALTER TABLE work_items ADD COLUMN needs_you text;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute(
        "UPDATE work_items SET status = 'queued' WHERE status = 'needs_you';"
        "ALTER TABLE work_items DROP COLUMN needs_you;"
        "ALTER TABLE work_items DROP CONSTRAINT work_items_status_check;"
        "ALTER TABLE work_items ADD CONSTRAINT work_items_status_check "
        "CHECK (status IN ('queued', 'claimed', 'done'))")
