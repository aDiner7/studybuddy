"""A promotion code opens one free month per account, and a held payment is claimed once.

Codex's review of the promo month (2026-09-24) found two repeat free months.
A new Checkout Session is a new session id, and Stripe's first-time rule is
per Stripe customer, so another email bought another free month on the same
account: record_payment now refuses a second `promo_month` for a student.
And deleting an account cascaded its payments and set the hold's
`claimed_by` to NULL, so the same held payment was claimed again on the next
sign-in, paid opening months included; so did Stripe redelivering the
original event (second pass). `consumed_sessions` records every session
record_payment has ever accepted, keyed on nothing that a deletion cascades,
and a session in it is never accepted again. `claimed_at` still marks a hold
claimed through a deletion.

Revision ID: 0045
Revises: 0044
"""
from alembic import op

revision = "0045"
down_revision = "0044"

SQL = """
ALTER TABLE held_payments ADD COLUMN claimed_at timestamptz;
UPDATE held_payments SET claimed_at = received_at WHERE claimed_by IS NOT NULL;

-- No student column, so no cascade: a session once accepted stays accepted.
-- Only record_payment (SECURITY DEFINER) touches it; the default grant to the app is taken back.
CREATE TABLE consumed_sessions (
    session_id  text PRIMARY KEY,
    consumed_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON consumed_sessions FROM PUBLIC, studybuddy_app;
INSERT INTO consumed_sessions (session_id) SELECT session_id FROM payments ON CONFLICT DO NOTHING;
INSERT INTO consumed_sessions (session_id) SELECT session_id FROM held_payments
    WHERE claimed_by IS NOT NULL ON CONFLICT DO NOTHING;

CREATE OR REPLACE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer,
                                          p_product text, p_expires date, p_code text)
RETURNS boolean AS $$
DECLARE referrer uuid; earlier integer;
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student FOR UPDATE;
    SELECT count(*) INTO earlier FROM public.payments WHERE student_id = p_student AND product = 'first_month';
    -- One free month per account (Codex, 2026-09-24): a new checkout is a new session.
    IF p_product = 'promo_month' AND EXISTS (SELECT 1 FROM public.payments
                                             WHERE student_id = p_student AND product = 'promo_month') THEN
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
    IF p_product = 'first_month' AND p_code IS NOT NULL AND earlier = 0 THEN
        SELECT id INTO referrer FROM public.students WHERE referral_code = p_code AND id <> p_student;
        IF referrer IS NOT NULL THEN
            INSERT INTO public.referrals (student_id, referred_student_id, session_id)
            VALUES (referrer, p_student, p_session) ON CONFLICT DO NOTHING;
        END IF;
    END IF;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""

DOWN = """
CREATE OR REPLACE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer,
                                          p_product text, p_expires date, p_code text)
RETURNS boolean AS $$
DECLARE referrer uuid; earlier integer;
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student FOR UPDATE;
    SELECT count(*) INTO earlier FROM public.payments WHERE student_id = p_student AND product = 'first_month';
    INSERT INTO public.payments (student_id, session_id, amount_cents, product, expires_on, referral_code)
    VALUES (p_student, p_session, p_amount, p_product, p_expires, p_code)
    ON CONFLICT (session_id) DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    UPDATE public.students SET state = 'active', expires_on = GREATEST(coalesce(expires_on, p_expires), p_expires)
    WHERE id = p_student;
    IF p_product = 'first_month' AND p_code IS NOT NULL AND earlier = 0 THEN
        SELECT id INTO referrer FROM public.students WHERE referral_code = p_code AND id <> p_student;
        IF referrer IS NOT NULL THEN
            INSERT INTO public.referrals (student_id, referred_student_id, session_id)
            VALUES (referrer, p_student, p_session) ON CONFLICT DO NOTHING;
        END IF;
    END IF;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

DROP TABLE consumed_sessions;
ALTER TABLE held_payments DROP COLUMN claimed_at;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute(DOWN)
