"""Where a new account came from (agent discovery plan, Ari, 2026-11-11).

`students.signup_source` is the host that sent the visitor to StudyBuddy's public pages (`Referer`), or its
`utm_source`, kept in a cookie for 30 days and written once at a new account's first sign-in, in the student's
own scope. A host only: never a path, a query or a user agent. `admin_signup_sources(p_days, p_now)` counts the
last `p_days` of sign-ups by source for the admin dashboard, which picks out the AI ones; the billing role's,
like admin_activation (0143). Counts only.

Revision ID: 0172
Revises: 0171
"""
from alembic import op

revision = "0172"
down_revision = "0171"

UP = """
ALTER TABLE students ADD COLUMN signup_source text CHECK (char_length(signup_source) <= 64);
GRANT UPDATE (signup_source) ON students TO studybuddy_app;

CREATE FUNCTION admin_signup_sources(p_days integer DEFAULT 30, p_now timestamptz DEFAULT now())
RETURNS TABLE (source text, signups integer) AS $$
    SELECT s.signup_source, count(*)::integer FROM public.students s
     WHERE s.state <> 'deleted'
       AND s.created_at > p_now - make_interval(days => p_days)
       AND s.created_at <= p_now
     GROUP BY s.signup_source
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION admin_signup_sources(integer, timestamptz) FROM public;
GRANT EXECUTE ON FUNCTION admin_signup_sources(integer, timestamptz) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_signup_sources(integer, timestamptz)")
    op.execute("REVOKE UPDATE (signup_source) ON students FROM studybuddy_app")
    op.execute("ALTER TABLE students DROP COLUMN signup_source")
