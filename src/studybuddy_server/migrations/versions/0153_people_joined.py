"""The month a person joined their company, as the page the agent found them on says (decision 2026-10-26): someone
who joined in the last year is a recent hire, read again at every re-check, so the label ends a year on.

Revision ID: 0153
Revises: 0152
"""
from alembic import op

revision = "0153"
down_revision = "0152"


def upgrade() -> None:
    op.execute("ALTER TABLE people ADD COLUMN joined date")


def downgrade() -> None:
    op.execute("UPDATE people SET archetype = 'peer_engineer' WHERE archetype = 'recent_hire'")
    op.execute("ALTER TABLE people DROP COLUMN joined")
