"""A door for the nightly job: the ids of students whose night should run.
Ids only; everything about each student is then read under that
student's own scope.

Revision ID: 0011
Revises: 0010
"""
from alembic import op

revision = "0011"
down_revision = "0010"

SQL = """
CREATE OR REPLACE FUNCTION linked_students() RETURNS SETOF uuid AS $$
    SELECT s.id FROM public.students s JOIN public.student_secrets sec ON sec.student_id = s.id
    WHERE s.state IN ('waitlist', 'active') AND sec.canvas_token IS NOT NULL
    ORDER BY s.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION linked_students() FROM public;
GRANT EXECUTE ON FUNCTION linked_students() TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION linked_students()")
