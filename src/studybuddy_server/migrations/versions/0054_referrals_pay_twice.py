"""Referrals pay twice, in cash or a free month (decision 2026-09-29).

Since the free trial opened at sign-up with no card (0052), a friend who
signed up at StudyBuddy carried no referral code, and the Subscribe button
carried the friend's own code, which record_payment ignores. So no
referrer was credited. The shared link is now StudyBuddy's `/r/<code>`, and the
account stores who sent it (`students.referred_by`, set once, never to
oneself, never after a paid charge).

record_payment now writes a reward at the friend's first and third paid
charge (`first_month` or `renewal` above $0; the trial, promo months and
$0 invoices do not count), one row per stage. The referrer is the stored
one, else the first code a payment carried that is someone else's. No
reward when the referrer shares the friend's Canvas user or the Stripe
customer that paid. The kind, cash or a month, is the referrer's choice
when the reward is earned.

A refund is one charge: it voids the latest reward still owed for that
friend, once per charge id. If nothing is owed, what was already paid gets
a negative line, owed, stage -1 or -3, so the next payout nets it (the
unmerged referral-void branch voided owed rows only).

Revision ID: 0054
Revises: 0053
"""
from alembic import op

revision = "0054"
down_revision = "0053"

SQL = """
ALTER TABLE students ADD COLUMN referred_by uuid REFERENCES students(id) ON DELETE SET NULL;
ALTER TABLE student_facts ADD COLUMN referral_reward text NOT NULL DEFAULT 'cash'
    CHECK (referral_reward IN ('cash', 'month'));
ALTER TABLE referrals ADD COLUMN stage smallint NOT NULL DEFAULT 1;
ALTER TABLE referrals ADD COLUMN kind text NOT NULL DEFAULT 'cash' CHECK (kind IN ('cash', 'month'));
ALTER TABLE referrals ADD COLUMN voided_at timestamptz;
ALTER TABLE referrals DROP CONSTRAINT referrals_status_check;
ALTER TABLE referrals ADD CONSTRAINT referrals_status_check CHECK (status IN ('owed', 'paid', 'void'));
DROP INDEX referrals_once_per_referred;
CREATE UNIQUE INDEX referrals_once_per_stage ON referrals (referred_student_id, stage);

DROP FUNCTION record_payment(uuid, text, integer, text, date, text);
CREATE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer,
                               p_product text, p_expires date, p_code text, p_customer text DEFAULT NULL)
RETURNS boolean AS $$
DECLARE referrer uuid; paid_n integer; carried text; reward text;
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student FOR UPDATE;
    -- One free month and one free week per account (0045, 0049).
    IF p_product IN ('promo_month', 'trial') AND EXISTS (SELECT 1 FROM public.payments
                                                        WHERE student_id = p_student AND product = p_product) THEN
        RETURN false;
    END IF;
    INSERT INTO public.consumed_sessions (session_id) VALUES (p_session) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO public.payments (student_id, session_id, amount_cents, product, expires_on, referral_code)
    VALUES (p_student, p_session, p_amount, p_product, p_expires, p_code)
    ON CONFLICT (session_id) DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    UPDATE public.students SET state = 'active', expires_on = GREATEST(coalesce(expires_on, p_expires), p_expires)
    WHERE id = p_student;
    IF p_amount <= 0 OR p_product NOT IN ('first_month', 'renewal') THEN
        RETURN true;
    END IF;
    SELECT count(*) INTO paid_n FROM public.payments
     WHERE student_id = p_student AND amount_cents > 0 AND product IN ('first_month', 'renewal');
    IF paid_n NOT IN (1, 3) THEN
        RETURN true;
    END IF;
    SELECT referred_by INTO referrer FROM public.students WHERE id = p_student;
    IF referrer IS NULL THEN
        -- The first code a payment carried that belongs to someone else: a
        -- Stripe-direct referral link, or the trial's code (0049).
        SELECT s.id INTO referrer FROM public.payments p JOIN public.students s ON s.referral_code = p.referral_code
         WHERE p.student_id = p_student AND s.id <> p_student ORDER BY p.paid_at, p.id LIMIT 1;
    END IF;
    IF referrer IS NULL OR referrer = p_student THEN
        RETURN true;
    END IF;
    IF EXISTS (SELECT 1 FROM public.student_secrets a JOIN public.student_secrets b ON a.canvas_user_id = b.canvas_user_id
                WHERE a.student_id = referrer AND b.student_id = p_student AND a.canvas_user_id IS NOT NULL)
       OR (p_customer IS NOT NULL AND EXISTS (SELECT 1 FROM public.stripe_customers
                                               WHERE customer = p_customer AND student_id = referrer)) THEN
        RETURN true;
    END IF;
    SELECT referral_reward INTO reward FROM public.student_facts WHERE student_id = referrer;
    INSERT INTO public.referrals (student_id, referred_student_id, session_id, stage, kind)
    VALUES (referrer, p_student, p_session, CASE WHEN paid_n = 1 THEN 1 ELSE 3 END, coalesce(reward, 'cash'))
    ON CONFLICT DO NOTHING;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION record_payment(uuid, text, integer, text, date, text, text) FROM public;
GRANT EXECUTE ON FUNCTION record_payment(uuid, text, integer, text, date, text, text) TO studybuddy_billing;

-- The app role's door: the signed-in student names who sent them, once.
CREATE FUNCTION set_referrer(p_code text) RETURNS boolean AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid; them uuid;
BEGIN
    IF me IS NULL THEN RETURN false; END IF;
    SELECT id INTO them FROM public.students WHERE referral_code = p_code AND id <> me AND state <> 'deleted';
    IF them IS NULL THEN RETURN false; END IF;
    UPDATE public.students SET referred_by = them
     WHERE id = me AND referred_by IS NULL
       AND NOT EXISTS (SELECT 1 FROM public.payments WHERE student_id = me AND amount_cents > 0);
    RETURN FOUND;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION set_referrer(text) FROM public;
GRANT EXECUTE ON FUNCTION set_referrer(text) TO studybuddy_app;

-- The referrer's own friends, masked: the Settings card.
CREATE FUNCTION my_referrals()
RETURNS TABLE (friend uuid, friend_email text, paid integer, stage smallint, amount_cents integer,
               status text, kind text) AS $$
    WITH me AS (SELECT nullif(current_setting('studybuddy.student_id', true), '')::uuid AS id),
    friends AS (
        SELECT t.id, t.email FROM public.students t, me WHERE t.referred_by = me.id
        UNION
        SELECT t.id, t.email FROM public.referrals r JOIN public.students t ON t.id = r.referred_student_id, me
         WHERE r.student_id = me.id)
    SELECT f.id, left(f.email, 1) || '•••@' || split_part(f.email, '@', 2),
           (SELECT count(*)::integer FROM public.payments p
             WHERE p.student_id = f.id AND p.amount_cents > 0 AND p.product IN ('first_month', 'renewal')),
           r.stage, r.amount_cents, r.status, r.kind
    FROM friends f LEFT JOIN public.referrals r
      ON r.referred_student_id = f.id AND r.student_id = (SELECT id FROM me)
    ORDER BY f.email, r.stage
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION my_referrals() FROM public;
GRANT EXECUTE ON FUNCTION my_referrals() TO studybuddy_app;

-- The billing role's door for a refunded charge.
CREATE FUNCTION refund_referrals(p_referred uuid, p_charge text) RETURNS integer AS $$
DECLARE n integer; p record;
BEGIN
    -- One refund is one charge: a resend of the same event changes nothing.
    INSERT INTO public.consumed_sessions (session_id) VALUES ('refund:' || p_charge) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN 0; END IF;
    -- The latest reward still owed for that friend, not every one.
    UPDATE public.referrals SET status = 'void', voided_at = now()
     WHERE id = (SELECT id FROM public.referrals
                  WHERE referred_student_id = p_referred AND status = 'owed' AND stage > 0
                  ORDER BY stage DESC LIMIT 1);
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n > 0 THEN RETURN n; END IF;
    SELECT o.student_id, o.amount_cents, o.stage, o.kind INTO p FROM public.referrals o
     WHERE o.referred_student_id = p_referred AND o.status = 'paid' AND o.stage > 0
       AND NOT EXISTS (SELECT 1 FROM public.referrals c WHERE c.referred_student_id = p_referred
                        AND c.stage = -o.stage)
     ORDER BY o.stage DESC LIMIT 1;
    IF NOT FOUND THEN RETURN 0; END IF;
    INSERT INTO public.referrals (student_id, referred_student_id, session_id, amount_cents, stage, kind)
    VALUES (p.student_id, p_referred, 'refund:' || p_charge, -p.amount_cents, -p.stage, p.kind)
    ON CONFLICT DO NOTHING;
    GET DIAGNOSTICS n = ROW_COUNT;
    RETURN n;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION refund_referrals(uuid, text) FROM public;
GRANT EXECUTE ON FUNCTION refund_referrals(uuid, text) TO studybuddy_billing;

DROP FUNCTION owed_referrals();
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
"""

DOWN = """
DROP FUNCTION owed_referrals();
CREATE FUNCTION owed_referrals()
RETURNS TABLE (referral_id uuid, referrer_email text, payout_handle text, referred_email text,
               amount_cents integer, status text, created_at timestamptz, paid_at timestamptz) AS $$
    SELECT r.id, s.email, f.payout_handle, t.email, r.amount_cents, r.status, r.created_at, r.paid_at
    FROM public.referrals r
    JOIN public.students s ON s.id = r.student_id
    LEFT JOIN public.student_facts f ON f.student_id = s.id
    JOIN public.students t ON t.id = r.referred_student_id
    ORDER BY r.status DESC, r.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION owed_referrals() FROM public;
GRANT EXECUTE ON FUNCTION owed_referrals() TO studybuddy_billing;
DROP FUNCTION refund_referrals(uuid, text), my_referrals(), set_referrer(text);
DROP FUNCTION record_payment(uuid, text, integer, text, date, text, text);
-- Stage-3 rows and clawbacks have no place in the old ledger; void rows go back to owed,
-- so check the payouts page against Stripe's refunds before paying after a downgrade.
DELETE FROM referrals WHERE stage <> 1;
UPDATE referrals SET status = 'owed' WHERE status = 'void';
DROP INDEX referrals_once_per_stage;
CREATE UNIQUE INDEX referrals_once_per_referred ON referrals (referred_student_id);
ALTER TABLE referrals DROP CONSTRAINT referrals_status_check;
ALTER TABLE referrals ADD CONSTRAINT referrals_status_check CHECK (status IN ('owed', 'paid'));
ALTER TABLE referrals DROP COLUMN voided_at, DROP COLUMN kind, DROP COLUMN stage;
ALTER TABLE student_facts DROP COLUMN referral_reward;
ALTER TABLE students DROP COLUMN referred_by;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    import importlib
    op.execute(DOWN)
    op.execute(importlib.import_module("studybuddy_server.migrations.versions.0049_free_week").SQL)
    op.execute("REVOKE ALL ON FUNCTION record_payment(uuid, text, integer, text, date, text) FROM public; "
               "GRANT EXECUTE ON FUNCTION record_payment(uuid, text, integer, text, date, text) TO studybuddy_billing;")
