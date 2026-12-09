"""The student's agents save memories on their own, used at once (decision 2026-10-26): no line waits for the
student's Use any more, so the lines that were waiting are used now.

Revision ID: 0150
Revises: 0149
"""
from alembic import op

revision = "0150"
down_revision = "0149"


def upgrade() -> None:
    op.execute("UPDATE student_memory SET state = 'used' WHERE state = 'waiting'")


def downgrade() -> None:
    pass        # which lines were waiting is not kept: they stay used
