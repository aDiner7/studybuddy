"""How the student writes (decision 2026-10-19, the student's voice): a short style profile, kept on their
preferences, never their emails.

Revision ID: 0131
Revises: 0130
"""
from alembic import op

revision = "0131"
down_revision = "0130"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN careers_voice jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN careers_voice")
