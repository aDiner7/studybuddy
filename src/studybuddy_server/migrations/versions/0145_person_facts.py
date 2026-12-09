"""When each person was last re-checked on their page, whether the page no longer names them, and the dated facts
about them a message cites (decision 2026-10-24, accurate people and personal facts). Private (row security), in
the account export, deleted with the student and with the person.

Revision ID: 0145
Revises: 0144
"""
from alembic import op

revision = "0145"
down_revision = "0144"

UP = """
ALTER TABLE people ADD COLUMN verified_at timestamptz, ADD COLUMN gone_at timestamptz;
UPDATE people SET verified_at = found_at;
ALTER TABLE people ALTER COLUMN verified_at SET DEFAULT now(), ALTER COLUMN verified_at SET NOT NULL;
CREATE TABLE person_facts (
    student_id  uuid NOT NULL,
    person_key  text NOT NULL,
    fact_key    text NOT NULL,
    fact        text NOT NULL CHECK (char_length(fact) <= 300),
    source_url  text NOT NULL,
    fact_date   date NOT NULL,
    found_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, person_key, fact_key),
    FOREIGN KEY (student_id, person_key) REFERENCES people (student_id, person_key) ON DELETE CASCADE
);
SELECT private_table('person_facts');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE person_facts; ALTER TABLE people DROP COLUMN gone_at, DROP COLUMN verified_at")
