"""The goal is the student's again (decision 2026-10-04).

`preferences.goal` takes a third value, `understand`: depth over hours, picked
in Settings. Every earlier answer stays as it is.

Revision ID: 0090
Revises: 0089
"""
from alembic import op

revision = "0090"
down_revision = "0089"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences DROP CONSTRAINT preferences_goal_check; "
               "ALTER TABLE preferences ADD CONSTRAINT preferences_goal_check "
               "CHECK (goal IN ('maintain', 'improve', 'understand'))")


def downgrade() -> None:
    op.execute("UPDATE preferences SET goal = 'improve' WHERE goal = 'understand'; "
               "ALTER TABLE preferences DROP CONSTRAINT preferences_goal_check; "
               "ALTER TABLE preferences ADD CONSTRAINT preferences_goal_check CHECK (goal IN ('maintain', 'improve'))")
