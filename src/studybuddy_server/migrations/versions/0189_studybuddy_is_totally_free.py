"""StudyBuddy is totally free (decision 2026-11-21): with STUDYBUDDY_REFERRALS off the night reopens every account the
friends wall locked. `locked_accounts` names each expired account the admin did not end with End access (0179);
`reopen_locked` gives one of them a $0 comp through record_payment's door, the way the three-friends unlock did
(0177). One student per call, each in its own transaction, so the night never holds one student's row while it
waits on another's, which an account's deletion can hold while it clears `referred_by` (Codex pass 1). The billing
role can call both but still cannot read students.

Revision ID: 0189
Revises: 0188
"""
from alembic import op

revision = "0189"
down_revision = "0188"

UP = """
CREATE FUNCTION locked_accounts() RETURNS SETOF uuid AS $$
    SELECT id FROM public.students WHERE state = 'expired' AND NOT access_ended ORDER BY id
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;

CREATE FUNCTION reopen_locked(p_student uuid, p_until date) RETURNS boolean AS $$
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student AND state = 'expired' AND NOT access_ended FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;
    PERFORM set_config('studybuddy.follow_reopen', 'on', true);
    RETURN public.record_payment(p_student, 'free:' || p_student || ':' || CURRENT_DATE, 0, 'comp', p_until, NULL);
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION locked_accounts() FROM public;
REVOKE ALL ON FUNCTION reopen_locked(uuid, date) FROM public;
GRANT EXECUTE ON FUNCTION locked_accounts() TO studybuddy_billing;
GRANT EXECUTE ON FUNCTION reopen_locked(uuid, date) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION reopen_locked(uuid, date); DROP FUNCTION locked_accounts()")
