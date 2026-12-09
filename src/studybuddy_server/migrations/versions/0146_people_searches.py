"""When the student's agent last searched a company's public pages for the people who decide on its jobs and found
nobody (decision 2026-10-24, find people), so the week asks again only after 30 days. Private (row security), in the
account export, deleted with the student.

Revision ID: 0146
Revises: 0145
"""
from alembic import op

revision = "0146"
down_revision = "0145"

UP = """
CREATE TABLE people_searches (
    student_id   uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    company_key  text NOT NULL,
    searched_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, company_key)
);
SELECT private_table('people_searches');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE people_searches")
