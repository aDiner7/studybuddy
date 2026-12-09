"""The free week at sign-up, no card (decision 2026-09-29): `open_week`.

The app read `waitlist` and then granted the week, so a paid webhook landing
between the two left a trial recorded after the month (Codex, 2026-09-29).
The state is checked here, under the lock `record_payment` takes too, and
only a `waitlist` account gets the week.

Revision ID: 0052
Revises: 0051
"""
from alembic import op

revision = "0052"
down_revision = "0051"

SQL = """
CREATE OR REPLACE FUNCTION open_week(p_student uuid, p_expires date) RETURNS boolean AS $$
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student AND state = 'waitlist' FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;
    RETURN public.record_payment(p_student, 'week:' || p_student::text, 0, 'trial', p_expires, NULL);
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION open_week(uuid, date) FROM public;
GRANT EXECUTE ON FUNCTION open_week(uuid, date) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION open_week(uuid, date)")
