"""Lecture material text is pooled per course (PRD §10): the second
student in a section never downloads or extracts a deck again.

Revision ID: 0013
Revises: 0012
"""
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.execute("ALTER TABLE course_materials ADD COLUMN text text, ADD COLUMN posted_on date")


def downgrade() -> None:
    op.execute("ALTER TABLE course_materials DROP COLUMN text, DROP COLUMN posted_on")
