"""StudyBuddy Careers uses the student's own Apollo, through their own agent (plan 2026-10-12, A1): a person's work
email may be one Apollo verified, `apollo`. Going back, such an address is dropped: the old check has no word for it.

Revision ID: 0108
Revises: 0107
"""
from alembic import op

revision = "0108"
down_revision = "0107"


def upgrade() -> None:
    op.execute("ALTER TABLE people DROP CONSTRAINT people_email_basis_check")
    op.execute("ALTER TABLE people ADD CONSTRAINT people_email_basis_check "
               "CHECK (email_basis IN ('given', 'published', 'apollo', 'guessed'))")


def downgrade() -> None:
    op.execute("UPDATE people SET email = NULL, email_basis = NULL WHERE email_basis = 'apollo'")
    op.execute("ALTER TABLE people DROP CONSTRAINT people_email_basis_check")
    op.execute("ALTER TABLE people ADD CONSTRAINT people_email_basis_check "
               "CHECK (email_basis IN ('given', 'published', 'guessed'))")
