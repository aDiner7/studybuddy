"""The free week (decision 2026-09-25): record_payment learns the `trial`.

The Payment Link now takes the card and gives seven days free. The $0
checkout is a `trial` payment: once per account, like the free month, so a
second checkout is not a second week. The referral it carries is paid on
the account's first real charge, the first paid renewal, because the
checkout itself no longer takes money. Everything else is 0045's function.

Revision ID: 0049
Revises: 0048
"""
from alembic import op

revision = "0049"
down_revision = "0048"

SQL = """
CREATE OR REPLACE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer,
                                          p_product text, p_expires date, p_code text)
RETURNS boolean AS $$
DECLARE referrer uuid; earlier integer; paid_before integer; carried text;
BEGIN
    PERFORM 1 FROM public.students WHERE id = p_student FOR UPDATE;
    SELECT count(*) INTO earlier FROM public.payments WHERE student_id = p_student AND product = 'first_month';
    SELECT count(*) INTO paid_before FROM public.payments
        WHERE student_id = p_student AND amount_cents > 0 AND product IN ('first_month', 'renewal');
    -- One free month per account (Codex, 2026-09-24): a new checkout is a new session.
    -- One free week per account, the same way (2026-09-25).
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
    IF p_product = 'first_month' AND earlier = 0 THEN
        carried := p_code;
    ELSIF p_product = 'renewal' AND p_amount > 0 AND paid_before = 0 THEN
        -- The first real charge after a free week pays the code the week carried.
        SELECT referral_code INTO carried FROM public.payments
        WHERE student_id = p_student AND product = 'trial' AND referral_code IS NOT NULL LIMIT 1;
    END IF;
    IF carried IS NOT NULL THEN
        SELECT id INTO referrer FROM public.students WHERE referral_code = carried AND id <> p_student;
        IF referrer IS NOT NULL THEN
            INSERT INTO public.referrals (student_id, referred_student_id, session_id)
            VALUES (referrer, p_student, p_session) ON CONFLICT DO NOTHING;
        END IF;
    END IF;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    # 0045's function is the one to go back to; re-run its SQL rather than keep a copy here.
    import importlib
    op.execute(importlib.import_module("studybuddy_server.migrations.versions.0045_promo_once_and_holds_claimed_once").SQL)
