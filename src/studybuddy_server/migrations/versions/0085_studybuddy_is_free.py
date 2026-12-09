"""StudyBuddy is free (decision 2026-10-03): an account that ran out of a paid or
trial month is open again, since nothing is paid any more. The billing tables
and functions stay, so charging can come back by configuration alone.

Revision ID: 0085
Revises: 0084
"""
from alembic import op

revision = "0085"
down_revision = "0084"

SQL = "UPDATE students SET state = 'active' WHERE state = 'expired'"


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    pass   # which accounts were expired is not kept; the sweep expires them again once billing is back on
