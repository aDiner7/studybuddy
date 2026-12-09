"""The first-night milestone is backfilled for agents already connected.

Setup's last step is now earned by the agent's first call on a later night
(milestone agent_scheduled, 2026-09-25), not by the handshake. A student
whose agent first called on an earlier campus day already had that step
green under the old rule; without this row their step would reopen until
the next run, and Today would then greet them as newly set up. The row
carries the first call's time, so it reads as long done. Idempotent.

Revision ID: 0048
Revises: 0047
"""
from alembic import op

revision = "0048"
down_revision = "0047"

SQL = """
INSERT INTO milestones (student_id, name, at)
SELECT m.student_id, 'agent_scheduled', m.at FROM milestones m
JOIN students s ON s.id = m.student_id LEFT JOIN universities u ON u.id = s.university_id
WHERE m.name = 'agent_connected' AND s.state <> 'deleted'
  AND (m.at AT TIME ZONE coalesce(u.timezone, 'America/New_York'))::date
      < (now() AT TIME ZONE coalesce(u.timezone, 'America/New_York'))::date
ON CONFLICT DO NOTHING;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    # A backfilled row is indistinguishable from one the agent earned.
    pass
