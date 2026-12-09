"""The recordings helper (decision 2026-09-07, helper only): a device
token issued from Settings, shown once, stored hashed; a door resolves it.
Transcripts land in course_materials as kind 'transcript'.

Revision ID: 0018
Revises: 0017
"""
from alembic import op

revision = "0018"
down_revision = "0017"

SQL = """
CREATE TABLE helper_tokens (
    token_hash text PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    label      text,
    created_at timestamptz NOT NULL DEFAULT now(),
    last_used  timestamptz,
    revoked    boolean NOT NULL DEFAULT false
);
SELECT private_table('helper_tokens');

-- A transcript has no Canvas file id, and NULLs are distinct in a UNIQUE
-- constraint: the same transcript posted twice must still be one row.
CREATE UNIQUE INDEX course_materials_transcript_once ON course_materials (course_id, content_hash)
    WHERE canvas_file_id IS NULL;

CREATE OR REPLACE FUNCTION helper_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.helper_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND NOT t.revoked AND st.state IN ('waitlist', 'active')
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION helper_student(text) FROM public;
GRANT EXECUTE ON FUNCTION helper_student(text) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP INDEX course_materials_transcript_once; DROP FUNCTION helper_student(text); "
               "DROP TABLE helper_tokens")
