"""The run record (hosted-behavior §4 step 10): one row per nightly job
or connector run, with the step it failed at and the change report.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"

SQL = """
CREATE TABLE runs (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind        text NOT NULL,                 -- nightly|connector|onboarding
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    status      text NOT NULL DEFAULT 'running'
                CHECK (status IN ('running','ok','partial','failed')),
    failed_step text,
    changes     jsonb NOT NULL DEFAULT '[]'::jsonb,
    error       text
);
CREATE INDEX runs_student_started ON runs (student_id, started_at DESC);
SELECT private_table('runs');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE runs")
