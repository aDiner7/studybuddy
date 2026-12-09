"""A referral's free month, approved in one press (decision 2026-09-30, slice 3).

A reward remembers the Stripe transaction that credited it (`stripe_txn`),
written the moment Stripe answers and before access is touched, so a second
press, a retry or a crash half way never credits twice; and when the morning
alert told Ari about it (`notified_at`), so it is announced once.

`approve_month` is the whole of the StudyBuddy side in one transaction: a comp a
month past the day the referrer's StudyBuddy ends, through `record_payment` as any
comp is, and the reward marked given. `student_customers` is what an account's
Stripe customers are, for the credit and for cancelling a subscription when an
account is ended or deleted. `owed_referrals` gains the referrer's id, the day
their StudyBuddy ends and whether Stripe knows them, so the admin page shows the
facts beside the button. All the billing role's.

Revision ID: 0063
Revises: 0062
"""
from alembic import op

revision = "0063"
down_revision = "0062"

ACTIONS = "'comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast'"

UP = f"""
ALTER TABLE referrals ADD COLUMN stripe_txn text, ADD COLUMN notified_at timestamptz;
ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check;
ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ({ACTIONS}, 'approve'));

DROP FUNCTION owed_referrals();
CREATE FUNCTION owed_referrals()
RETURNS TABLE (referral_id uuid, referrer_email text, payout_handle text, referred_email text,
               amount_cents integer, status text, created_at timestamptz, paid_at timestamptz,
               stage smallint, kind text, referrer uuid, referrer_ends date, has_customer boolean, stripe_txn text) AS $$
    SELECT r.id, s.email, f.payout_handle, t.email, r.amount_cents, r.status, r.created_at, r.paid_at,
           r.stage, r.kind, s.id, s.expires_on,
           EXISTS (SELECT 1 FROM public.stripe_customers c WHERE c.student_id = s.id), r.stripe_txn
    FROM public.referrals r
    JOIN public.students s ON s.id = r.student_id
    LEFT JOIN public.student_facts f ON f.student_id = s.id
    JOIN public.students t ON t.id = r.referred_student_id
    ORDER BY CASE r.status WHEN 'owed' THEN 0 WHEN 'paid' THEN 1 ELSE 2 END, r.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE FUNCTION student_customers(p_student uuid) RETURNS SETOF text AS $$
    SELECT c.customer FROM public.stripe_customers c WHERE c.student_id = p_student ORDER BY c.linked_at DESC
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

-- Stripe has credited this reward: write the transaction down, once.
CREATE FUNCTION referral_credited(p_referral uuid, p_txn text) RETURNS boolean AS $$
    UPDATE public.referrals SET stripe_txn = p_txn
     WHERE id = p_referral AND stripe_txn IS NULL AND status = 'owed' AND kind = 'month' RETURNING true
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE FUNCTION approve_month(p_referral uuid) RETURNS date AS $$
DECLARE who uuid; ends date; until date;
BEGIN
    SELECT student_id INTO who FROM public.referrals WHERE id = p_referral;
    IF who IS NULL THEN RETURN NULL; END IF;
    -- The student row first, then the reward: the order record_payment takes.
    SELECT expires_on INTO ends FROM public.students WHERE id = who AND state <> 'deleted' FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    PERFORM 1 FROM public.referrals
      WHERE id = p_referral AND status = 'owed' AND kind = 'month' AND stage > 0 FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    until := GREATEST(coalesce(ends, CURRENT_DATE), CURRENT_DATE) + 31;
    PERFORM public.record_payment(who, 'reward:' || p_referral, 0, 'comp', until, NULL);
    UPDATE public.referrals SET status = 'paid', paid_at = now() WHERE id = p_referral;
    RETURN until;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION owed_referrals(), student_customers(uuid), referral_credited(uuid, text), approve_month(uuid) FROM public;
GRANT EXECUTE ON FUNCTION owed_referrals(), student_customers(uuid), referral_credited(uuid, text), approve_month(uuid)
      TO studybuddy_billing;
"""

DOWN = f"""
DROP FUNCTION student_customers(uuid), referral_credited(uuid, text), approve_month(uuid), owed_referrals();
CREATE FUNCTION owed_referrals()
RETURNS TABLE (referral_id uuid, referrer_email text, payout_handle text, referred_email text,
               amount_cents integer, status text, created_at timestamptz, paid_at timestamptz,
               stage smallint, kind text) AS $$
    SELECT r.id, s.email, f.payout_handle, t.email, r.amount_cents, r.status, r.created_at, r.paid_at,
           r.stage, r.kind
    FROM public.referrals r
    JOIN public.students s ON s.id = r.student_id
    LEFT JOIN public.student_facts f ON f.student_id = s.id
    JOIN public.students t ON t.id = r.referred_student_id
    ORDER BY CASE r.status WHEN 'owed' THEN 0 WHEN 'paid' THEN 1 ELSE 2 END, r.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION owed_referrals() FROM public;
GRANT EXECUTE ON FUNCTION owed_referrals() TO studybuddy_billing;
DELETE FROM admin_actions WHERE action = 'approve';
ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check;
ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ({ACTIONS}));
ALTER TABLE referrals DROP COLUMN stripe_txn, DROP COLUMN notified_at;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
