"""The per-student calendar feed (hosted-behavior §8): a secret in the
URL is the credential, so resolving it is a SECURITY DEFINER door like
the session cookie.

Revision ID: 0005
Revises: 0004
"""
from alembic import op

revision = "0005"
down_revision = "0004"

SQL = """
CREATE TABLE feeds (
    student_id uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    secret     text NOT NULL UNIQUE,
    rotated_at timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('feeds');

CREATE OR REPLACE FUNCTION feed_student(p_secret text)
RETURNS uuid AS $$
    SELECT f.student_id FROM public.feeds f JOIN public.students st ON st.id = f.student_id
    WHERE f.secret = p_secret AND st.state IN ('active', 'waitlist')
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION feed_student(text) FROM public;
GRANT EXECUTE ON FUNCTION feed_student(text) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION feed_student(text); DROP TABLE feeds")
