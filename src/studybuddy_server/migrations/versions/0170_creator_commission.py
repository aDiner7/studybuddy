"""Creators earn cash on paying students, and nothing before (decision 2026-11-10).

An account the admin marks `students.creator` earns $3 at a referred student's first counted charge and $1 at each
of counted charges 2 to 12. A counted charge is a positive `first_month` or `renewal` with no discount applied; a
discounted charge, a trial, a promo month, a $0 renewal and a comp earn nothing and use up no stage. A referred
founding member earns a creator nothing. Every other referrer keeps 0054's free month at the first and third
charge, counted as before.

A reward belongs to its Stripe invoice: `payments.invoice`, `held_payments.invoice` and `referrals.invoice`. A
refund or dispute is resolved to its invoice and `reverse_invoice` reverses that invoice's own reward, cash or a
free month, once:
void while owed, a negative line of the same amount (`reverses` naming the reward) once paid. A reversal that
arrives before its payment is kept in `pending_reversals`, and the reward is born void. Both doors take one
advisory lock on the invoice, so a refund racing its payment ends in one void reward.

A positive cash reward is payable 14 days after it is earned: `owed_referrals` says when (`payable_at`), and
`mark_referral_paid` refuses it sooner. A clawback has no hold.

Revision ID: 0170
Revises: 0169
"""
from pathlib import Path

from alembic import op

revision = "0170"
down_revision = "0169"

ACTIONS = ("'comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast', 'approve', 'path_on', 'path_off', "
           "'followers', 'careers_grant', 'careers_revoke'")

LOCK = "PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.invoice:' || p_invoice, 0));"

UP = f"""
ALTER TABLE students ADD COLUMN creator boolean NOT NULL DEFAULT false;
ALTER TABLE payments ADD COLUMN invoice text, ADD COLUMN discounted boolean NOT NULL DEFAULT false;
ALTER TABLE held_payments ADD COLUMN invoice text, ADD COLUMN discounted boolean NOT NULL DEFAULT false;
ALTER TABLE referrals ADD COLUMN invoice text, ADD COLUMN reverses uuid REFERENCES referrals(id) ON DELETE CASCADE;
CREATE INDEX referrals_by_invoice ON referrals (invoice) WHERE invoice IS NOT NULL;

-- Refunds and disputes seen before their payment: no student, so no student_id; only the doors, as consumed_sessions (0045).
CREATE TABLE pending_reversals (invoice text PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(),
                                whole boolean NOT NULL DEFAULT true);
REVOKE ALL ON pending_reversals FROM PUBLIC, studybuddy_app;
CREATE TABLE refund_settlements (charge text PRIMARY KEY, way text NOT NULL CHECK (way IN ('invoice', 'legacy')),
                                 settled_at timestamptz NOT NULL DEFAULT now());
REVOKE ALL ON refund_settlements FROM PUBLIC, studybuddy_app;

ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check;
ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check
    CHECK (action IN ({ACTIONS}, 'creator_on', 'creator_off'));

-- 0166 made every new reward a month; a creator's cash rows pass.
CREATE OR REPLACE FUNCTION referral_is_a_month() RETURNS trigger AS $$
BEGIN
    IF NEW.kind = 'cash' AND EXISTS (SELECT 1 FROM public.students WHERE id = NEW.student_id AND creator) THEN
        RETURN NEW;
    END IF;
    NEW.kind := 'month';
    RETURN NEW;
END $$ LANGUAGE plpgsql SET search_path = public, pg_temp;

DROP FUNCTION record_payment(uuid, text, integer, text, date, text, text);
CREATE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer, p_product text, p_expires date,
                               p_code text, p_customer text DEFAULT NULL, p_invoice text DEFAULT NULL,
                               p_discounted boolean DEFAULT false)
RETURNS boolean AS $$
DECLARE referrer uuid; paid_n integer; reward text; is_creator boolean; counted boolean; void boolean := false;
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student FOR UPDATE;
    -- One free month and one free week per account (0045, 0049).
    IF p_product IN ('promo_month', 'trial') AND EXISTS (SELECT 1 FROM public.payments
                                                        WHERE student_id = p_student AND product = p_product) THEN
        RETURN false;
    END IF;
    INSERT INTO public.consumed_sessions (session_id) VALUES (p_session) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO public.payments (student_id, session_id, amount_cents, product, expires_on, referral_code,
                                 invoice, discounted)
    VALUES (p_student, p_session, p_amount, p_product, p_expires, p_code, p_invoice, coalesce(p_discounted, false))
    ON CONFLICT (session_id) DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    UPDATE public.students SET state = 'active', expires_on = GREATEST(coalesce(expires_on, p_expires), p_expires)
    WHERE id = p_student;
    IF p_amount <= 0 OR p_product NOT IN ('first_month', 'renewal') THEN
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
    SELECT creator INTO is_creator FROM public.students WHERE id = referrer;
    IF coalesce(is_creator, false) THEN
        -- A creator (decision 2026-11-10): cash per counted charge, never for a founder or a discounted charge.
        IF coalesce(p_discounted, false) OR (SELECT founding FROM public.students WHERE id = p_student) THEN
            RETURN true;
        END IF;
        SELECT count(*) INTO paid_n FROM public.payments
         WHERE student_id = p_student AND amount_cents > 0 AND product IN ('first_month', 'renewal') AND NOT discounted;
        IF paid_n > 12 THEN
            RETURN true;
        END IF;
        -- Its invoice is the reward's key, the one a refund reaches: no invoice, no cash (a subscription checkout
        -- always names one).
        IF p_invoice IS NULL THEN
            RETURN true;
        END IF;
        {LOCK}
        void := EXISTS (SELECT 1 FROM public.pending_reversals WHERE invoice = p_invoice);    -- cash: any refund
        INSERT INTO public.referrals (student_id, referred_student_id, session_id, stage, kind, amount_cents, invoice,
                                      status, voided_at)
        VALUES (referrer, p_student, p_session, paid_n, 'cash', CASE WHEN paid_n = 1 THEN 300 ELSE 100 END, p_invoice,
                CASE WHEN void THEN 'void' ELSE 'owed' END, CASE WHEN void THEN now() END)
        ON CONFLICT DO NOTHING;
        RETURN true;
    END IF;
    SELECT count(*) INTO paid_n FROM public.payments
     WHERE student_id = p_student AND amount_cents > 0 AND product IN ('first_month', 'renewal');
    IF paid_n NOT IN (1, 3) THEN
        RETURN true;
    END IF;
    SELECT referral_reward INTO reward FROM public.student_facts WHERE student_id = referrer;
    -- A month carries its invoice too, so a refund reverses the reward of the charge refunded, and nothing else.
    IF p_invoice IS NOT NULL THEN
        {LOCK}
        void := EXISTS (SELECT 1 FROM public.pending_reversals WHERE invoice = p_invoice AND whole);   -- a month: a full one
    END IF;
    INSERT INTO public.referrals (student_id, referred_student_id, session_id, stage, kind, invoice, status, voided_at)
    VALUES (referrer, p_student, p_session, CASE WHEN paid_n = 1 THEN 1 ELSE 3 END, coalesce(reward, 'cash'), p_invoice,
            CASE WHEN void THEN 'void' ELSE 'owed' END, CASE WHEN void THEN now() END)
    ON CONFLICT DO NOTHING;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION record_payment(uuid, text, integer, text, date, text, text, text, boolean) FROM public;
GRANT EXECUTE ON FUNCTION record_payment(uuid, text, integer, text, date, text, text, text, boolean) TO studybuddy_billing;

-- 0054's latest-reward refund, only for a refund no invoice can be named for: never a creator's cash. A refund
-- that names an invoice is settled by that invoice alone (below), so one refund never reverses two rewards: a
-- free month from before 0170, which has no invoice, is not taken back by such a refund (accepted, 2026-11-10).
CREATE OR REPLACE FUNCTION refund_referrals(p_referred uuid, p_charge text) RETURNS integer AS $$
DECLARE n integer; p record;
BEGIN
    -- One refund is one charge: a resend of the same event changes nothing.
    INSERT INTO public.consumed_sessions (session_id) VALUES ('refund:' || p_charge) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN 0; END IF;
    -- The latest reward still owed for that friend, not every one.
    UPDATE public.referrals SET status = 'void', voided_at = now()
     WHERE id = (SELECT id FROM public.referrals
                  WHERE referred_student_id = p_referred AND status = 'owed' AND stage > 0
                    AND NOT (kind = 'cash' AND invoice IS NOT NULL)
                  ORDER BY stage DESC LIMIT 1);
    GET DIAGNOSTICS n = ROW_COUNT;
    IF n > 0 THEN RETURN n; END IF;
    SELECT o.student_id, o.amount_cents, o.stage, o.kind INTO p FROM public.referrals o
     WHERE o.referred_student_id = p_referred AND o.status = 'paid' AND o.stage > 0
       AND NOT (o.kind = 'cash' AND o.invoice IS NOT NULL)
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

-- A refund or dispute on an invoice: its own reward, cash or month, reversed once (decision 2026-11-10). 1: reversed
-- now; 0: this invoice's reward, already reversed; -1: no reward has the invoice, so the caller may try 0054's way.
CREATE FUNCTION reverse_invoice(p_invoice text, p_full boolean DEFAULT true) RETURNS integer AS $$
DECLARE r record;
BEGIN
    IF p_invoice IS NULL OR p_invoice = '' THEN RETURN 0; END IF;
    {LOCK}
    SELECT id, student_id, referred_student_id, amount_cents, stage, status, kind INTO r FROM public.referrals
     WHERE invoice = p_invoice AND stage > 0 FOR UPDATE;
    IF NOT FOUND THEN
        INSERT INTO public.pending_reversals (invoice, whole) VALUES (p_invoice, p_full)
        ON CONFLICT (invoice) DO UPDATE SET whole = pending_reversals.whole OR EXCLUDED.whole;
        RETURN -1;                                   -- no reward has this invoice (yet)
    END IF;
    -- A partial refund takes back a creator's cash; a free month only a full refund or a dispute, as 0054 did.
    IF r.kind = 'month' AND NOT p_full THEN
        RETURN 0;
    END IF;
    IF r.status = 'owed' THEN
        UPDATE public.referrals SET status = 'void', voided_at = now() WHERE id = r.id;
        RETURN 1;
    END IF;
    IF r.status = 'paid' THEN
        INSERT INTO public.referrals (student_id, referred_student_id, session_id, amount_cents, stage, kind, invoice,
                                      reverses)
        VALUES (r.student_id, r.referred_student_id, 'reverse:' || p_invoice, -r.amount_cents, -r.stage, r.kind,
                p_invoice, r.id)
        ON CONFLICT DO NOTHING;
        RETURN CASE WHEN FOUND THEN 1 ELSE 0 END;
    END IF;
    RETURN 0;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION reverse_invoice(text, boolean) FROM public;
GRANT EXECUTE ON FUNCTION reverse_invoice(text, boolean) TO studybuddy_billing;


-- Whether a refund could touch a reward keyed by invoice: an account is a creator, or such a reward exists. The
-- webhook asks Stripe about a refund only then.
CREATE FUNCTION any_creator() RETURNS boolean AS $$
    SELECT EXISTS (SELECT 1 FROM public.students WHERE creator)
        OR EXISTS (SELECT 1 FROM public.referrals WHERE invoice IS NOT NULL AND stage > 0)
        OR EXISTS (SELECT 1 FROM public.pending_reversals) OR EXISTS (SELECT 1 FROM public.refund_settlements)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION any_creator() FROM public;
GRANT EXECUTE ON FUNCTION any_creator() TO studybuddy_billing;

-- How a refunded charge took a reward back, written only when one was: a later delivery of the same refund goes
-- no other way, so one refund reverses one reward. Read and written under the charge's lock (billing._refund).
CREATE FUNCTION refund_settled(p_charge text) RETURNS text AS $$
    SELECT way FROM public.refund_settlements WHERE charge = p_charge
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
CREATE FUNCTION settle_refund(p_charge text, p_way text) RETURNS void AS $$
    INSERT INTO public.refund_settlements (charge, way) VALUES (p_charge, p_way) ON CONFLICT DO NOTHING
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION refund_settled(text), settle_refund(text, text) FROM public;
GRANT EXECUTE ON FUNCTION refund_settled(text), settle_refund(text, text) TO studybuddy_billing;

CREATE FUNCTION set_creator(p_student uuid, p_on boolean) RETURNS boolean AS $$
    UPDATE public.students SET creator = p_on WHERE id = p_student AND creator <> p_on AND state <> 'deleted'
    RETURNING true
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION set_creator(uuid, boolean) FROM public;
GRANT EXECUTE ON FUNCTION set_creator(uuid, boolean) TO studybuddy_billing;

CREATE FUNCTION is_creator(p_student uuid) RETURNS boolean AS $$
    SELECT coalesce((SELECT creator FROM public.students WHERE id = p_student), false)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION is_creator(uuid) FROM public;
GRANT EXECUTE ON FUNCTION is_creator(uuid) TO studybuddy_billing;

DROP FUNCTION owed_referrals();
CREATE FUNCTION owed_referrals()
RETURNS TABLE (referral_id uuid, referrer_email text, payout_handle text, referred_email text,
               amount_cents integer, status text, created_at timestamptz, paid_at timestamptz,
               stage smallint, kind text, referrer uuid, referrer_ends date, has_customer boolean, stripe_txn text,
               payable_at timestamptz) AS $$
    SELECT r.id, s.email, f.payout_handle, t.email, r.amount_cents, r.status, r.created_at, r.paid_at,
           r.stage, r.kind, s.id, s.expires_on,
           EXISTS (SELECT 1 FROM public.stripe_customers c WHERE c.student_id = s.id), r.stripe_txn,
           CASE WHEN r.kind = 'cash' AND r.amount_cents > 0 AND r.invoice IS NOT NULL
                THEN r.created_at + interval '14 days' END
    FROM public.referrals r
    JOIN public.students s ON s.id = r.student_id
    LEFT JOIN public.student_facts f ON f.student_id = s.id
    JOIN public.students t ON t.id = r.referred_student_id
    ORDER BY CASE r.status WHEN 'owed' THEN 0 WHEN 'paid' THEN 1 ELSE 2 END, r.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION owed_referrals() FROM public;
GRANT EXECUTE ON FUNCTION owed_referrals() TO studybuddy_billing;

-- A creator's reward (it has an invoice) is paid no sooner than 14 days after it was earned; a clawback, or cash
-- earned before 2026-11-08, at once.
CREATE OR REPLACE FUNCTION mark_referral_paid(p_id uuid) RETURNS boolean AS $$
    UPDATE public.referrals SET status = 'paid', paid_at = now()
     WHERE id = p_id AND status = 'owed'
       AND NOT (kind = 'cash' AND amount_cents > 0 AND invoice IS NOT NULL AND created_at > now() - interval '14 days')
    RETURNING true
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
"""

DOWN = f"""
CREATE OR REPLACE FUNCTION refund_referrals(p_referred uuid, p_charge text) RETURNS integer AS $$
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
CREATE OR REPLACE FUNCTION mark_referral_paid(p_id uuid) RETURNS boolean AS $$
    UPDATE public.referrals SET status = 'paid', paid_at = now() WHERE id = p_id AND status = 'owed'
    RETURNING true
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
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
REVOKE ALL ON FUNCTION owed_referrals() FROM public;
GRANT EXECUTE ON FUNCTION owed_referrals() TO studybuddy_billing;
DROP FUNCTION refund_settled(text), settle_refund(text, text), set_creator(uuid, boolean), is_creator(uuid), any_creator(), reverse_invoice(text, boolean);
DROP FUNCTION record_payment(uuid, text, integer, text, date, text, text, text, boolean);
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
    # 0054's record_payment, as it stood: its CREATE through its GRANT, read from that migration's own text.
    old = Path(__file__).with_name("0054_referrals_pay_twice.py").read_text()
    body = old[old.index("CREATE FUNCTION record_payment"):]
    op.execute(body[:body.index("TO studybuddy_billing;") + len("TO studybuddy_billing;")])
    op.execute("""
CREATE OR REPLACE FUNCTION referral_is_a_month() RETURNS trigger AS $$
BEGIN
    NEW.kind := 'month';
    RETURN NEW;
END $$ LANGUAGE plpgsql SET search_path = public, pg_temp;
""")
    op.execute("DELETE FROM admin_actions WHERE action IN ('creator_on', 'creator_off')")
    op.execute("ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check")
    op.execute(f"ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ({ACTIONS}))")
    op.execute("DROP TABLE refund_settlements; DROP TABLE pending_reversals; DROP INDEX referrals_by_invoice; "
               "ALTER TABLE referrals DROP COLUMN reverses, DROP COLUMN invoice; "
               "ALTER TABLE held_payments DROP COLUMN discounted, DROP COLUMN invoice; "
               "ALTER TABLE payments DROP COLUMN discounted, DROP COLUMN invoice; "
               "ALTER TABLE students DROP COLUMN creator")
