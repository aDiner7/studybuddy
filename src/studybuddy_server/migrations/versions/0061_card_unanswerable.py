"""A card the student could not answer stays retired (decision 2026-09-30).

The nightly build un-retires a card whose question is still in the note's
quiz. "Can't answer this" on the card retires it and sets `unanswerable`,
and the build leaves such a card retired for as long as the question reads
the same; a rewritten question hashes differently and is a new card.

Revision ID: 0061
Revises: 0060
"""
from alembic import op

revision = "0061"
down_revision = "0060"


def upgrade() -> None:
    op.execute("ALTER TABLE cards ADD COLUMN unanswerable boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE cards DROP COLUMN unanswerable")
