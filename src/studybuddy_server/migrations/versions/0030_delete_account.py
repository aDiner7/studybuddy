"""A student deletes their own account from Settings (decision
2026-09-07, retention). studybuddy_app may not DELETE from students, so the
door is a SECURITY DEFINER function that only deletes the student the
connection is scoped to; every private table cascades.

Revision ID: 0030
Revises: 0029
"""
from alembic import op

revision = "0030"
down_revision = "0029"

SQL = """
CREATE OR REPLACE FUNCTION delete_account(p_student uuid) RETURNS integer AS $$
    WITH d AS (DELETE FROM public.students
               WHERE id = p_student AND p_student = public.studybuddy_student() RETURNING 1)
    SELECT count(*)::integer FROM d
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION delete_account(uuid) FROM public;
GRANT EXECUTE ON FUNCTION delete_account(uuid) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION delete_account(uuid)")
