"""Two doors through row-level security, and the first university.

Sign-in has no student yet, and a session cookie has to be resolved
before a scope can be set. Both go through SECURITY DEFINER functions
owned by the migration role: studybuddy_app can call them and nothing else on
those tables outside a scope. Each returns one uuid or NULL.

Every relation inside a door is schema-qualified and the search_path
ends in pg_temp, so a temporary table named `sessions` created by the
caller cannot shadow the real one (Postgres's own SECURITY DEFINER
guidance).

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"

SQL = """
-- Sign-in: find or create the student for a verified Google identity.
-- A deleted student's rows are gone, so a returning identity starts over.
CREATE OR REPLACE FUNCTION sign_in(p_sub text, p_email text, p_name text)
RETURNS uuid AS $$
    INSERT INTO public.students (google_sub, email, name)
    VALUES (p_sub, p_email, p_name)
    ON CONFLICT (google_sub) DO UPDATE
        SET email = EXCLUDED.email,
            name  = coalesce(EXCLUDED.name, public.students.name)
    RETURNING id
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

-- Session cookie -> student, only while the session and the account live.
CREATE OR REPLACE FUNCTION session_student(p_hash text)
RETURNS uuid AS $$
    SELECT s.student_id
    FROM public.sessions s JOIN public.students st ON st.id = s.student_id
    WHERE s.token_hash = p_hash
      AND s.expires_at > now()
      AND st.state <> 'deleted'
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION sign_in(text, text, text) FROM public;
REVOKE ALL ON FUNCTION session_student(text) FROM public;
GRANT EXECUTE ON FUNCTION sign_in(text, text, text) TO studybuddy_app;
GRANT EXECUTE ON FUNCTION session_student(text) TO studybuddy_app;

INSERT INTO universities (slug, name, canvas_origin, timezone)
VALUES ('yu', 'Yeshiva University', 'https://yu.instructure.com', 'America/New_York')
ON CONFLICT (slug) DO NOTHING;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION sign_in(text, text, text); DROP FUNCTION session_student(text);")
