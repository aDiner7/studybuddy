"""StudyBuddy checks a guessed address with its own Reacher (decision 2026-10-19, plan T2): what the check said and of which
address, the address a mail server rejected (so the same guess never comes back), a `verified` basis, and a shared
count per company domain per day with how long a catch-all domain is left alone.

Revision ID: 0129
Revises: 0123
"""
from alembic import op

revision = "0129"
down_revision = "0123"


def upgrade() -> None:
    op.execute("ALTER TABLE people ADD COLUMN check_result text, ADD COLUMN checked_at timestamptz, "
               "ADD COLUMN checked_email text, ADD COLUMN rejected_emails text[] NOT NULL DEFAULT '{}'")
    op.execute("ALTER TABLE people DROP CONSTRAINT people_email_basis_check")
    op.execute("ALTER TABLE people ADD CONSTRAINT people_email_basis_check "
               "CHECK (email_basis IN ('given', 'published', 'apollo', 'verified', 'guessed'))")
    op.execute("CREATE TABLE reacher_domains (domain text PRIMARY KEY, day date NOT NULL DEFAULT current_date, "
               "n integer NOT NULL DEFAULT 0, catch_all_until timestamptz)")
    # Every ask made for a student today, whatever came of it, counted under the same lock (security review).
    op.execute("CREATE TABLE reacher_students (student_id uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE, "
               "day date NOT NULL DEFAULT current_date, n integer NOT NULL DEFAULT 0)")
    # Private like every per-student table, so the export reads only the student's own row (Codex, PR 296).
    op.execute("SELECT private_table('reacher_students')")


def downgrade() -> None:
    op.execute("DROP TABLE reacher_students")
    op.execute("DROP TABLE reacher_domains")
    op.execute("UPDATE people SET email_basis = 'guessed' WHERE email_basis = 'verified'")
    op.execute("ALTER TABLE people DROP CONSTRAINT people_email_basis_check")
    op.execute("ALTER TABLE people ADD CONSTRAINT people_email_basis_check "
               "CHECK (email_basis IN ('given', 'published', 'apollo', 'guessed'))")
    op.execute("ALTER TABLE people DROP COLUMN check_result, DROP COLUMN checked_at, DROP COLUMN checked_email, "
               "DROP COLUMN rejected_emails")
