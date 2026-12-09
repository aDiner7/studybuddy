"""The Canvas extension's files (decision 2026-10-12).

A student whose school forbids access tokens is linked by a Chrome
extension that reads their Canvas with their own sign-in and posts what it
read. Those bytes and their text came from the student's browser, not from
Canvas, so they are private to that student: they never enter the pooled
`course_materials`, which every classmate's notes and syllabus are read
from. `data` is the file as the extension sent it, kept while the file is
in the student's latest listing; `text` is what was read from it.

Revision ID: 0110
Revises: 0109
"""
from alembic import op

revision = "0110"
down_revision = "0109"

UP = """
CREATE TABLE extension_files (
    student_id     uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    canvas_file_id bigint NOT NULL,
    canvas_course_id bigint,               -- the course it was listed under: kept while that course's Files is denied
    file_key       text NOT NULL,          -- staging._file_key: id, updated_at and size
    data           bytea,
    text           text,
    course_id      uuid REFERENCES courses(id),
    filename       text,
    kind           text,                   -- 'slides' or 'practice', as course_materials
    posted_on      date,
    received_at    timestamptz NOT NULL DEFAULT now(),
    asked_at       timestamptz,            -- when a listing last asked for it: the oldest are asked first
    PRIMARY KEY (student_id, canvas_file_id, file_key)
);
SELECT private_table('extension_files');

-- A course's own grading standard as the student's extension read it: theirs, beside the pooled one.
ALTER TABLE enrolments ADD COLUMN grading_scale jsonb;

CREATE OR REPLACE FUNCTION linked_students() RETURNS SETOF uuid AS $$
    SELECT s.id FROM public.students s WHERE s.state IN ('waitlist', 'active') AND (
        EXISTS (SELECT 1 FROM public.student_secrets sec WHERE sec.student_id = s.id AND sec.canvas_token IS NOT NULL)
        OR EXISTS (SELECT 1 FROM public.canvas_snapshots cs WHERE cs.student_id = s.id AND cs.endpoint = 'extension_sync'))
    ORDER BY s.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
"""

DOWN = """
CREATE OR REPLACE FUNCTION linked_students() RETURNS SETOF uuid AS $$
    SELECT s.id FROM public.students s JOIN public.student_secrets sec ON sec.student_id = s.id
    WHERE s.state IN ('waitlist', 'active') AND sec.canvas_token IS NOT NULL
    ORDER BY s.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
DROP TABLE extension_files;
ALTER TABLE enrolments DROP COLUMN grading_scale;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
