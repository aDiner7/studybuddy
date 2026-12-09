"""Pass A of the Codex review, 2026-09-08.

1. The billing and admin doors leave the app role. A new NOLOGIN role
   `studybuddy_billing` alone may record payments, expire and purge accounts,
   read the payout ledger and mark it paid, and touch held_payments; the
   webhook, the nightly expiry and the admin page connect as it through
   their own login. A request in a student's scope cannot reach them.
2. Recordings are the student's, not the course's: a private table.
   Transcripts pooled earlier are moved to their uploader where one can
   be told (none can: nothing named the uploader) and otherwise dropped.
3. Revoking the connector burns outstanding authorization codes.
4. A refresh token presented twice reveals a theft: doors to find the
   consumed token's family and revoke it whole.
5. A referral is rewarded once per referred student.
6. The old refresh door also answers for consumed tokens' families.

Revision ID: 0023
Revises: 0022
"""
from alembic import op

revision = "0023"
down_revision = "0022"

SQL = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studybuddy_billing') THEN
        CREATE ROLE studybuddy_billing NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO studybuddy_billing;

REVOKE ALL ON FUNCTION record_payment(uuid, text, integer, text, date, text), student_by_email(text),
              expire_accounts(date), purge_accounts(date), owed_referrals(), mark_referral_paid(uuid)
       FROM studybuddy_app;
GRANT EXECUTE ON FUNCTION record_payment(uuid, text, integer, text, date, text), student_by_email(text),
              expire_accounts(date), purge_accounts(date), owed_referrals(), mark_referral_paid(uuid)
       TO studybuddy_billing;
REVOKE ALL ON held_payments FROM studybuddy_app;
GRANT SELECT, INSERT, UPDATE ON held_payments TO studybuddy_billing;

-- Recordings are private.
CREATE TABLE recordings (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id   uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id    uuid NOT NULL REFERENCES courses(id),
    filename     text NOT NULL,
    posted_on    date NOT NULL,
    content_hash text NOT NULL,
    text         text NOT NULL,
    created_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, course_id, content_hash)
);
SELECT private_table('recordings');
DELETE FROM course_materials WHERE kind = 'transcript';
DROP INDEX IF EXISTS course_materials_transcript_once;

-- A consumed refresh token names its family; revoking a family is one call.
CREATE OR REPLACE FUNCTION consumed_refresh_family(p_hash text) RETURNS uuid AS $$
    SELECT t.family FROM public.connector_tokens t
    WHERE t.token_hash = p_hash AND t.kind = 'refresh' AND t.revoked
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
CREATE OR REPLACE FUNCTION revoke_token_family(p_family uuid) RETURNS integer AS $$
    WITH r AS (UPDATE public.connector_tokens SET revoked = true WHERE family = p_family AND NOT revoked RETURNING 1)
    SELECT count(*)::integer FROM r
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION consumed_refresh_family(text), revoke_token_family(uuid) FROM public;
GRANT EXECUTE ON FUNCTION consumed_refresh_family(text), revoke_token_family(uuid) TO studybuddy_app;

-- One reward per referred student, ever.
CREATE UNIQUE INDEX referrals_once_per_referred ON referrals (referred_student_id);
CREATE OR REPLACE FUNCTION record_payment(p_student uuid, p_session text, p_amount integer,
                                          p_product text, p_expires date, p_code text)
RETURNS boolean AS $$
DECLARE referrer uuid; earlier integer;
BEGIN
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
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP INDEX referrals_once_per_referred; DROP FUNCTION consumed_refresh_family(text), "
               "revoke_token_family(uuid); DROP TABLE recordings")
