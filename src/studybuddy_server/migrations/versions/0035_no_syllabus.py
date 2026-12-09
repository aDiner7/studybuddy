"""A student may say a class has no syllabus (2026-09-16).

Today names the classes with no readable syllabus and points to the upload
under Settings. Some classes never publish one -- the trial student's
Talmud course had a single file -- and without a way out that line would
stand for the whole term. The choice is the student's, per class, so it
lives on their enrolment and reaches no one else in the section.

Revision ID: 0035
Revises: 0034
"""
from alembic import op

revision = "0035"
down_revision = "0034"


def upgrade() -> None:
    op.execute("ALTER TABLE enrolments ADD COLUMN no_syllabus boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE enrolments DROP COLUMN no_syllabus")
