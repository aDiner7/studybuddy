"""A default nightly hour for every set-up account (G2 activation, 2026-10-22).

G1 sets `preferences.run_hour` from the study window when Meet Finn is
answered, and the sign-up trigger (0078) already gives every new account a
preferences row with `run_hour` defaulting to 2, so no reader sees a missing
hour. This is the belt-and-braces backfill for any legacy account that
finished setup without a preferences row: it is given one at the default
night hour. A row that already exists is never touched, so a hour the
student chose in Settings is never overridden.

Revision ID: 0141
Revises: 0140
"""
from alembic import op

revision = "0141"
down_revision = "0140"

# 2 is the column default from 0042 (jobs.DEFAULT_NIGHT_HOUR): StudyBuddy's own
# hour, the agent's being the one after (mcp.agent_hour).
UP = """
INSERT INTO preferences (student_id, run_hour)
SELECT s.id, 2 FROM students s
WHERE s.state <> 'deleted'
  AND NOT EXISTS (SELECT 1 FROM preferences p WHERE p.student_id = s.id)
ON CONFLICT (student_id) DO NOTHING;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    # A default hour cannot be un-defaulted; the rows stay, as 0078's backfill does.
    pass
