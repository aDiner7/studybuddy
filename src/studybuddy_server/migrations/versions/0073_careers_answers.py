"""Careers: the student's standard answers (decision 2026-10-01, the
student's agent fills an application, and the student submits it).

`careers_answers` on preferences, beside the search: what an application
form asks that only the student knows (a phone, a city, links, whether they
may work in the US and need sponsorship, a salary line, and whether the
voluntary questions are declined), and when they said it. On preferences
because it is one row a student, exported and deleted with it.

Revision ID: 0073
Revises: 0072
"""
from alembic import op

revision = "0073"
down_revision = "0072"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN careers_answers jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN careers_answers")
