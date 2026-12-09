"""An enrolment Canvas stops listing goes inactive (kept for history, out of
the feed), separate from the student's own dropped flag. And a backfill for
0007: legacy snapshot rows get their course from the payload only where it
names a course the student is enrolled in; the rest are dropped and come
back on the next successful fetch.

Revision ID: 0008
Revises: 0007
"""
from alembic import op

revision = "0008"
down_revision = "0007"

SQL = """
ALTER TABLE enrolments ADD COLUMN active boolean NOT NULL DEFAULT true;

UPDATE canvas_snapshots cs SET course_canvas_id = co.canvas_course_id
FROM enrolments e JOIN courses co ON co.id = e.course_id
WHERE cs.course_canvas_id IS NULL AND cs.endpoint <> 'watch_state'
  AND e.student_id = cs.student_id
  AND cs.payload->>'course_id' ~ '^[0-9]{1,18}$'
  AND (cs.payload->>'course_id')::bigint = co.canvas_course_id;

DELETE FROM canvas_snapshots WHERE course_canvas_id IS NULL AND endpoint <> 'watch_state';
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("ALTER TABLE enrolments DROP COLUMN active")
