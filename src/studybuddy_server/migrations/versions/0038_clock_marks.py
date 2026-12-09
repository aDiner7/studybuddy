"""A once-a-day clock task is claimed in the database, not in memory.

2026-09-17: three identical alerts reached the phone in half an hour. The
worker kept "the 07:00 check ran today" in a local variable, so every
restart after 07:00 (a deploy, a secret change) ran the check and sent it
again, and two workers would each have sent their own. One row per task
and day; whoever inserts it first runs the task. No student data and no
student_id, so it is not a private table; only the owner role, which the
check already runs as, touches it.

Revision ID: 0038
Revises: 0037
"""
from alembic import op

revision = "0038"
down_revision = "0037"

SQL = """
CREATE TABLE clock_marks (
    name text NOT NULL,
    day  date NOT NULL,
    at   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (name, day)
);
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE clock_marks")
