"""When the agent was last asked to tell an extension student their Chrome has gone quiet (Ari, 2026-11-09).

whoami hands `canvas_sync.ask` once per quiet stretch: a listing older than 48 hours with no ask since it
came. This is that ask's time, written by whoami in the student's own scope.

Revision ID: 0169
Revises: 0168
"""
from alembic import op

revision = "0169"
down_revision = "0168"


def upgrade() -> None:
    op.execute("ALTER TABLE students ADD COLUMN chrome_nudged_at timestamptz")
    op.execute("GRANT UPDATE (chrome_nudged_at) ON students TO studybuddy_app")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (chrome_nudged_at) ON students FROM studybuddy_app")
    op.execute("ALTER TABLE students DROP COLUMN chrome_nudged_at")
