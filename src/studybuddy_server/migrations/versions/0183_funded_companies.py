"""Companies that just raised a pre-seed or seed round, as the student's agent found them in funding news (decision
2026-11-19): once a company a student, five a week; for 90 days the week asks for the people there, founders first.
Private (row security), in the account export, deleted with the student.

Revision ID: 0183
Revises: 0182
"""
from alembic import op

revision = "0183"
down_revision = "0182"

UP = """
CREATE TABLE funded_companies (
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    company_key   text NOT NULL,
    company       text NOT NULL,
    site          text,
    round         text NOT NULL CHECK (round IN ('pre_seed', 'seed')),
    amount_usd    bigint,
    announced_on  date NOT NULL,
    source_url    text NOT NULL,
    why           text NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, company_key)
);
SELECT private_table('funded_companies');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE funded_companies")
