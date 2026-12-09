"""Careers, slice 3 (plan 2026-10-01, T8 and T9): the student's resume.

One row per student: the file's name and its words, the lines of it that
make a claim (`claims`), the ones the student ticked as true (`confirmed`)
and what they added that is not on it (`extras`), and the pass-or-fail
checklist with the version it was checked under. `tried_version` and
`tried_at` say the sorter was asked, answer or none, as on a job lead.
Its own table, not a fourth kind of upload: `uploads` feeds the Upload
page every student sees, and Careers is not theirs yet.

Revision ID: 0067
Revises: 0066
"""
from alembic import op

revision = "0067"
down_revision = "0066"

UP = """
CREATE TABLE resumes (
    student_id    uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    filename      text NOT NULL,
    text          text NOT NULL,
    content_hash  text NOT NULL,
    claims        jsonb NOT NULL DEFAULT '[]',
    confirmed     jsonb NOT NULL DEFAULT '[]',
    extras        jsonb NOT NULL DEFAULT '[]',
    checklist     jsonb,
    check_version text,
    tried_version text,
    tried_at      timestamptz,
    uploaded_at   timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('resumes');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE resumes")
