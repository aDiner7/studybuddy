"""Decision 2026-09-12: the connector returns an instructor's address only
when it is at the university's own domain, so a syllabus planted in a
course's Files cannot route a section's email to a stranger.

Revision ID: 0025
Revises: 0024
"""
from alembic import op

revision = "0025"
down_revision = "0024"


def upgrade() -> None:
    op.execute("ALTER TABLE universities ADD COLUMN email_domains text[] NOT NULL DEFAULT '{}'")
    op.execute("UPDATE universities SET email_domains = '{yu.edu}' WHERE slug = 'yu'")


def downgrade() -> None:
    op.execute("ALTER TABLE universities DROP COLUMN email_domains")
