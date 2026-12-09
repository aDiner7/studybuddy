"""The setup funnel, step by step (tracker G1, 2026-10-22).

`milestones` keeps the moments (signed in, Canvas linked, first run, agent
connected), once each. This keeps the steps in between, so the target of
G1 (sign-up to the first artifact in ten clicks and three inputs or fewer)
can be measured: one row per (student, step, action), with the first time
it happened, the latest, and how many times. Bounded by construction: a
page that reloads itself while it waits bumps a counter, never adds a row.
Private to the student and exported with the account.

Revision ID: 0135
Revises: 0134
"""
from alembic import op

revision = '0137'
down_revision = '0136'

UP = """
CREATE TABLE onboarding_events (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    step       text NOT NULL CHECK (char_length(step) BETWEEN 1 AND 40),
    action     text NOT NULL CHECK (char_length(action) BETWEEN 1 AND 40),
    first_at   timestamptz NOT NULL DEFAULT now(),
    last_at    timestamptz NOT NULL DEFAULT now(),
    n          integer NOT NULL DEFAULT 1 CHECK (n >= 1),
    PRIMARY KEY (student_id, step, action)
);
SELECT private_table('onboarding_events');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE onboarding_events")
