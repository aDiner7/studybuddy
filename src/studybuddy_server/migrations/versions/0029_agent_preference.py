"""Which agent a student starts a draft with (Ari, 2026-09-13): Muse by
default (decision 2026-09-12), Claude or ChatGPT by preference. The
Assignments row's "start with" link follows it.

Revision ID: 0029
Revises: 0028
"""
from alembic import op

revision = "0029"
down_revision = "0028"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN agent text NOT NULL DEFAULT 'muse' "
               "CHECK (agent IN ('muse', 'claude', 'chatgpt'))")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN agent")
