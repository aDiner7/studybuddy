"""Setup made for you (plan 2026-09-29): the student's goal, and the free
trial's ten days counted from the first finished run.

`preferences.goal` is `maintain` (keep the grades where they are) or
`improve` (raise them); NULL until the setup questions are answered, and a
skip answers `maintain`. The agent reads it from whoami.

`start_trial_clock` is the app's door, called when a run finishes: only a
sign-up trial account (the no-card `week:` trial, never a paid charge),
only on its first connector run, and never earlier than the date it has.
The date is clamped to around today so the app cannot hand it a far one.
The ten days are billing.TRIAL_DAYS; a test pins the two together.

Revision ID: 0055
Revises: 0054
"""
from alembic import op

revision = "0055"
down_revision = "0054"

SQL = """
ALTER TABLE preferences ADD COLUMN goal text CHECK (goal IN ('maintain', 'improve'));

CREATE FUNCTION start_trial_clock(p_today date) RETURNS boolean AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
BEGIN
    IF me IS NULL OR p_today NOT BETWEEN current_date - 1 AND current_date + 1 THEN
        RETURN false;
    END IF;
    PERFORM 1 FROM public.students WHERE id = me FOR UPDATE;
    IF NOT EXISTS (SELECT 1 FROM public.payments WHERE student_id = me AND product = 'trial'
                                                  AND session_id LIKE 'week:%')
       OR EXISTS (SELECT 1 FROM public.payments WHERE student_id = me AND amount_cents > 0)
       OR (SELECT count(*) FROM public.runs WHERE student_id = me AND kind = 'connector') <> 1 THEN
        RETURN false;
    END IF;
    UPDATE public.students SET expires_on = GREATEST(expires_on, p_today + 10)
     WHERE id = me AND state = 'active' AND expires_on < p_today + 10;
    RETURN FOUND;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION start_trial_clock(date) FROM public;
GRANT EXECUTE ON FUNCTION start_trial_clock(date) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION start_trial_clock(date); ALTER TABLE preferences DROP COLUMN goal")
