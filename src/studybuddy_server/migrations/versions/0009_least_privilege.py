"""Least privilege after the first security audit.

- The app role may update only what a student may change on their own
  row; state and expiry move only through a door the billing code calls.
- The migration table is off limits to the app role.
- The feed secret is stored hashed, like the session token: a dump must
  not be a list of every student's calendar URL.
- Expired sessions are purged through a door.
- A deleted account that signs in again starts over as waitlist.

Revision ID: 0009
Revises: 0008
"""
from alembic import op

revision = "0009"
down_revision = "0008"

SQL = """
REVOKE UPDATE ON students FROM studybuddy_app;
GRANT UPDATE (university_id, name) ON students TO studybuddy_app;
REVOKE ALL ON alembic_version FROM studybuddy_app;

CREATE OR REPLACE FUNCTION set_account_state(p_student uuid, p_state text, p_expires date)
RETURNS void AS $$
    UPDATE public.students SET state = p_state, expires_on = p_expires WHERE id = p_student
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION set_account_state(uuid, text, date) FROM public;
-- Granted to the billing role in the Stripe slice; nothing else may call it.

CREATE OR REPLACE FUNCTION sign_in(p_sub text, p_email text, p_name text)
RETURNS uuid AS $$
    INSERT INTO public.students (google_sub, email, name)
    VALUES (p_sub, p_email, p_name)
    ON CONFLICT (google_sub) DO UPDATE
        SET email = EXCLUDED.email,
            name  = coalesce(EXCLUDED.name, public.students.name),
            state = CASE WHEN public.students.state = 'deleted' THEN 'waitlist'
                         ELSE public.students.state END,
            expires_on = CASE WHEN public.students.state = 'deleted' THEN NULL
                              ELSE public.students.expires_on END
    RETURNING id
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

ALTER TABLE feeds RENAME COLUMN secret TO secret_hash;
DELETE FROM feeds;   -- plaintext secrets are not carried over; students rotate once

DROP FUNCTION feed_student(text);
CREATE FUNCTION feed_student(p_hash text)
RETURNS uuid AS $$
    SELECT f.student_id FROM public.feeds f JOIN public.students st ON st.id = f.student_id
    WHERE f.secret_hash = p_hash AND st.state IN ('active', 'waitlist')
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION feed_student(text) FROM public;
GRANT EXECUTE ON FUNCTION feed_student(text) TO studybuddy_app;

CREATE OR REPLACE FUNCTION purge_expired_sessions() RETURNS integer AS $$
    WITH gone AS (DELETE FROM public.sessions WHERE expires_at < now() RETURNING 1)
    SELECT count(*)::integer FROM gone
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION purge_expired_sessions() FROM public;
GRANT EXECUTE ON FUNCTION purge_expired_sessions() TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION purge_expired_sessions(); DROP FUNCTION set_account_state(uuid, text, date); "
        "ALTER TABLE feeds RENAME COLUMN secret_hash TO secret; "
        "GRANT UPDATE ON students TO studybuddy_app; GRANT SELECT, INSERT, UPDATE, DELETE ON alembic_version TO studybuddy_app"
    )
