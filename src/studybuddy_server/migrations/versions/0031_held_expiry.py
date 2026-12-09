"""A held payment keeps the expiry it bought (decision 2026-09-14, monthly
billing): a held renewal invoice claimed later must give its paid period,
not a fresh month. Held opening payments leave it NULL and buy a month
from the day they are claimed, as before.

Revision ID: 0031
Revises: 0030
"""
from alembic import op

revision = "0031"
down_revision = "0030"


def upgrade() -> None:
    op.execute("ALTER TABLE held_payments ADD COLUMN expires_on date")


def downgrade() -> None:
    op.execute("ALTER TABLE held_payments DROP COLUMN expires_on")
