"""StudyBuddy is $7.99 a month (decision 2026-11-08): every account that exists now is a founding member, comped
for good, so the nightly expiry that comes back with the Payment Link ends none of them. 0085 reopened the
expired accounts but kept their old end dates, and expire then purge would have closed and deleted them in
one night. `students.founding` marks them, and expiry and purge pass over a founder whatever a later payment
dates (Codex): a founder with a Stripe subscription still running can renew, and must not run out when it
stops. Each founder gets a $0 `comp` payment, so the admin's MRR counts them as comped until a real charge
comes after it. The follow gate is retired: `follow_release()` reopens every unfollowed account and takes its
messages down. A referral earns a free month only, never cash, from now on; cash already owed stands. The
trial is 7 days (billing.TRIAL_DAYS, which a test pins to this door): the clock the first finished run starts
(0055) gives 7, not 10.

Revision ID: 0166
Revises: 0165
"""
from alembic import op

revision = "0166"
down_revision = "0165"

CLOCK = """CREATE OR REPLACE FUNCTION start_trial_clock(p_today date) RETURNS boolean AS $$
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
    UPDATE public.students SET expires_on = GREATEST(expires_on, p_today + DAYS)
     WHERE id = me AND state = 'active' AND expires_on < p_today + DAYS;
    RETURN FOUND;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""

COMP = """
SELECT follow_release();
UPDATE students SET state = 'active', expires_on = NULL, founding = true WHERE state IN ('waitlist', 'active', 'expired');
INSERT INTO payments (student_id, session_id, amount_cents, product, expires_on)
SELECT id, 'founding:' || id::text, 0, 'comp', DATE '9999-12-31' FROM students WHERE founding
ON CONFLICT (session_id) DO NOTHING;
"""

SWEEP = """
CREATE OR REPLACE FUNCTION expire_accounts(p_today date) RETURNS integer AS $$
    WITH e AS (UPDATE public.students SET state = 'expired'
               WHERE state = 'active' AND NOT founding AND expires_on IS NOT NULL AND expires_on < p_today
               RETURNING 1)
    SELECT count(*)::integer FROM e
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION purge_accounts(p_today date) RETURNS integer AS $$
DECLARE ids uuid[]; n integer;
BEGIN
    SELECT coalesce(array_agg(id ORDER BY id), '{}') INTO ids FROM public.students
    WHERE state = 'expired' AND NOT founding AND expires_on IS NOT NULL AND expires_on < p_today - 30;
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || CAST(x AS text), 0))
    FROM unnest(ids) WITH ORDINALITY AS u(x, o) ORDER BY o;
    WITH d AS (DELETE FROM public.students
               WHERE id = ANY(ids) AND state = 'expired' AND NOT founding AND expires_on IS NOT NULL
                 AND expires_on < p_today - 30
               RETURNING 1)
    SELECT count(*)::integer INTO n FROM d;
    RETURN n;
END
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""

SQL = "ALTER TABLE students ADD COLUMN founding boolean NOT NULL DEFAULT false;" + COMP + SWEEP + """
UPDATE student_facts SET referral_reward = 'month' WHERE referral_reward <> 'month';
ALTER TABLE student_facts ALTER COLUMN referral_reward SET DEFAULT 'month';
CREATE FUNCTION referral_is_a_month() RETURNS trigger AS $$
BEGIN
    NEW.kind := 'month';
    RETURN NEW;
END $$ LANGUAGE plpgsql SET search_path = public, pg_temp;
CREATE TRIGGER referral_is_a_month BEFORE INSERT ON referrals
    FOR EACH ROW WHEN (NEW.stage > 0) EXECUTE FUNCTION referral_is_a_month();
""" + CLOCK.replace("DAYS", "7")


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    # Which accounts were comped, waiting or unfollowed is not kept.
    op.execute("DROP TRIGGER referral_is_a_month ON referrals; DROP FUNCTION referral_is_a_month(); "
               "ALTER TABLE student_facts ALTER COLUMN referral_reward SET DEFAULT 'cash'")
    op.execute(CLOCK.replace("DAYS", "10"))
    op.execute(SWEEP.replace(" AND NOT founding", ""))
    op.execute("ALTER TABLE students DROP COLUMN founding")
