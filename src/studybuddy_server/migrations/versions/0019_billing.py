"""Billing (hosted-behavior §11, decisions 2026-09-06 and 2026-09-07):
payments matched to a student, held payments for an email nobody has
signed in with, referral codes and the $10 ledger. State moves only
through the door; the webhook handler was its only caller when this
migration was written (the comp command joined it 2026-09-13). The nightly
expiry and the 30-day purge are doors too.

Revision ID: 0019
Revises: 0018
"""
from alembic import op

revision = "0019"
down_revision = "0018"

SQL = """
ALTER TABLE students ADD COLUMN referral_code text UNIQUE;
GRANT UPDATE (university_id, name, referral_code) ON students TO studybuddy_app;

CREATE TABLE payments (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    session_id    text NOT NULL UNIQUE,          -- Stripe checkout session: idempotency
    amount_cents  integer NOT NULL,
    product       text NOT NULL,                 -- first_month | semester
    paid_at       timestamptz NOT NULL DEFAULT now(),
    expires_on    date NOT NULL,
    referral_code text
);
SELECT private_table('payments');

CREATE TABLE held_payments (
    session_id    text PRIMARY KEY,
    email         text,
    amount_cents  integer NOT NULL,
    product       text NOT NULL,
    referral_code text,
    received_at   timestamptz NOT NULL DEFAULT now(),
    claimed_by    uuid REFERENCES students(id) ON DELETE SET NULL
);
REVOKE ALL ON held_payments FROM studybuddy_app;
GRANT SELECT, INSERT, UPDATE ON held_payments TO studybuddy_app;

CREATE TABLE referrals (
    id                  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id          uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,   -- the referrer
    referred_student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    session_id          text NOT NULL UNIQUE,
    amount_cents        integer NOT NULL DEFAULT 1000,   -- decision 2026-09-07: $10, the posters' figure
    status              text NOT NULL DEFAULT 'owed' CHECK (status IN ('owed', 'paid')),
    created_at          timestamptz NOT NULL DEFAULT now(),
    paid_at             timestamptz
);
SELECT private_table('referrals');

-- The webhook's door: activate, and credit the referrer, in one transaction.
CREATE OR REPLACE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer,
                                          p_product text, p_expires date, p_code text)
RETURNS boolean AS $$
DECLARE referrer uuid;
BEGIN
    INSERT INTO public.payments (student_id, session_id, amount_cents, product, expires_on, referral_code)
    VALUES (p_student, p_session, p_amount, p_product, p_expires, p_code)
    ON CONFLICT (session_id) DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    UPDATE public.students SET state = 'active', expires_on = GREATEST(coalesce(expires_on, p_expires), p_expires)
    WHERE id = p_student;
    IF p_product = 'first_month' AND p_code IS NOT NULL THEN
        SELECT id INTO referrer FROM public.students WHERE referral_code = p_code AND id <> p_student;
        IF referrer IS NOT NULL THEN
            INSERT INTO public.referrals (student_id, referred_student_id, session_id)
            VALUES (referrer, p_student, p_session) ON CONFLICT (session_id) DO NOTHING;
        END IF;
    END IF;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION student_by_email(p_email text) RETURNS uuid AS $$
    SELECT id FROM public.students WHERE lower(email) = lower(p_email) AND state <> 'deleted'
    ORDER BY created_at LIMIT 1
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

-- Nightly: active past its date goes read-only; read-only for 30 days goes.
CREATE OR REPLACE FUNCTION expire_accounts(p_today date) RETURNS integer AS $$
    WITH e AS (UPDATE public.students SET state = 'expired'
               WHERE state = 'active' AND expires_on IS NOT NULL AND expires_on < p_today RETURNING 1)
    SELECT count(*)::integer FROM e
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION purge_accounts(p_today date) RETURNS integer AS $$
    WITH d AS (DELETE FROM public.students
               WHERE state = 'expired' AND expires_on IS NOT NULL AND expires_on < p_today - 30 RETURNING 1)
    SELECT count(*)::integer FROM d
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION record_payment(uuid, text, integer, text, date, text), student_by_email(text),
              expire_accounts(date), purge_accounts(date) FROM public;
GRANT EXECUTE ON FUNCTION record_payment(uuid, text, integer, text, date, text), student_by_email(text),
              expire_accounts(date), purge_accounts(date) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute(
        "DROP FUNCTION record_payment(uuid, text, integer, text, date, text), student_by_email(text), "
        "expire_accounts(date), purge_accounts(date); DROP TABLE referrals, held_payments, payments; "
        "ALTER TABLE students DROP COLUMN referral_code"
    )
