"""Careers, slice 4, T12 and T13 (plan 2026-10-01): the second cut and the
items staged for the student's own agent.

A lead gains `cut`, the sorter's answers on its full posting read against
the resume, the version it was read under and the try stamp a lead's first
cut has, and `sent_at`, the student's own mark that they applied.
`work_items.kind` takes three kinds more, the things the agent writes for
Careers: a critique of the resume, a resume tailored to one posting, and
the answers a posting asks for.

Revision ID: 0069
Revises: 0068
"""
from alembic import op

revision = "0069"
down_revision = "0068"

SCHOOL = "'notes', 'homework', 'mock_exam', 'review'"
CAREERS = "'resume_critique', 'tailored_resume', 'application_answers'"

UP = f"""
ALTER TABLE job_leads ADD COLUMN cut jsonb, ADD COLUMN cut_version text, ADD COLUMN cut_tried_version text,
                      ADD COLUMN cut_tried_at timestamptz, ADD COLUMN sent_at timestamptz;
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({SCHOOL}, {CAREERS}));
"""

DOWN = f"""
DELETE FROM work_items WHERE kind IN ({CAREERS});
ALTER TABLE work_items DROP CONSTRAINT work_items_kind_check;
ALTER TABLE work_items ADD CONSTRAINT work_items_kind_check CHECK (kind IN ({SCHOOL}));
ALTER TABLE job_leads DROP COLUMN cut, DROP COLUMN cut_version, DROP COLUMN cut_tried_version,
                      DROP COLUMN cut_tried_at, DROP COLUMN sent_at;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
