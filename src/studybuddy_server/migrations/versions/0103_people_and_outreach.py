"""People the student's agent finds at a company, and the outreach record (decision 2026-10-11). Both private
(row security), in the account export, deleted with the student.

`people`: found on public pages only (never linkedin.com), with the page, an email and where it came from
(given, published, guessed). `outreach`: one row per person written to, by ref (`c:` a connection's
contact_key, `p:` a person's person_key): drafted, sent, replied or stopped, when each message to them went
(the first, then the follow-ups), the number of the last one drafted, and when the next one is due.

Revision ID: 0103
Revises: 0102
"""
from alembic import op

revision = "0103"
down_revision = "0102"

UP = """
CREATE TABLE people (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    person_key  text NOT NULL,
    name        text NOT NULL,
    title       text NOT NULL DEFAULT '',
    company     text NOT NULL,
    company_key text NOT NULL,
    archetype   text NOT NULL,
    source_url  text NOT NULL,
    email       text,
    email_basis text CHECK (email_basis IN ('given', 'published', 'guessed')),
    why         text NOT NULL DEFAULT '',
    found_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, person_key),
    CHECK ((email IS NULL) = (email_basis IS NULL))
);
CREATE INDEX people_company ON people (student_id, company_key);
SELECT private_table('people');
CREATE TABLE outreach (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    ref         text NOT NULL,
    channel     text NOT NULL CHECK (channel IN ('email', 'linkedin')),
    status      text NOT NULL CHECK (status IN ('drafted', 'sent', 'replied', 'stopped')),
    sends       timestamptz[] NOT NULL DEFAULT '{}',
    drafted     int NOT NULL DEFAULT 0,
    next_due    date,
    updated_at  timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, ref)
);
SELECT private_table('outreach');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE outreach; DROP TABLE people")
