"""Codex pass B, 2026-09-08.

3. Emphasis is the student's: it is counted from their notes and their
   recordings, so it lives per (student, course) under RLS. The pooled
   table is dropped with what it held.
4. Grants have a generation and families a revocation record: a token
   issued after its family was revoked, or after the student disconnected,
   is refused by the door, whatever order the transactions landed in.
13. record_payment locks the student row before it looks at history.

Revision ID: 0024
Revises: 0023
"""
from alembic import op

revision = "0024"
down_revision = "0023"

SQL = """
DROP TABLE course_emphasis;
CREATE TABLE student_emphasis (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_id   uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    topics      jsonb NOT NULL,
    computed_on date NOT NULL DEFAULT CURRENT_DATE,
    PRIMARY KEY (student_id, course_id)
);
SELECT private_table('student_emphasis');

ALTER TABLE students ADD COLUMN auth_generation integer NOT NULL DEFAULT 1;
GRANT UPDATE (university_id, name, referral_code, auth_generation) ON students TO studybuddy_app;
ALTER TABLE connector_tokens ADD COLUMN generation integer NOT NULL DEFAULT 1;
ALTER TABLE oauth_codes ADD COLUMN generation integer NOT NULL DEFAULT 1;
CREATE TABLE revoked_families (
    family     uuid PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    revoked_at timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('revoked_families');

CREATE OR REPLACE FUNCTION connector_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'access' AND NOT t.revoked
      AND t.expires_at > now() AND st.state IN ('waitlist', 'active')
      AND t.generation = st.auth_generation
      AND NOT EXISTS (SELECT 1 FROM public.revoked_families f WHERE f.family = t.family)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION refresh_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'refresh' AND NOT t.revoked
      AND t.expires_at > now() AND st.state IN ('waitlist', 'active')
      AND t.generation = st.auth_generation
      AND NOT EXISTS (SELECT 1 FROM public.revoked_families f WHERE f.family = t.family)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION oauth_code_student(p_hash text) RETURNS uuid AS $$
    SELECT c.student_id FROM public.oauth_codes c JOIN public.students st ON st.id = c.student_id
    WHERE c.code_hash = p_hash AND NOT c.used AND c.expires_at > now()
      AND c.generation = st.auth_generation
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

-- Student row first, then the family's tokens, then the families row: the
-- order every other path takes (disconnect, refresh, exchange), so a replay
-- revocation cannot deadlock a disconnect (Codex pass D). plpgsql, because
-- data-modifying CTEs run in no guaranteed order.
CREATE OR REPLACE FUNCTION revoke_token_family(p_family uuid) RETURNS integer AS $$
DECLARE sid uuid; n integer;
BEGIN
    SELECT student_id INTO sid FROM public.connector_tokens WHERE family = p_family LIMIT 1;
    IF sid IS NULL THEN RETURN 0; END IF;
    PERFORM 1 FROM public.students WHERE id = sid FOR UPDATE;
    UPDATE public.connector_tokens SET revoked = true WHERE family = p_family AND NOT revoked;
    GET DIAGNOSTICS n = ROW_COUNT;
    INSERT INTO public.revoked_families (family, student_id) VALUES (p_family, sid) ON CONFLICT DO NOTHING;
    RETURN n;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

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
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE revoked_families; ALTER TABLE oauth_codes DROP COLUMN generation; "
               "ALTER TABLE connector_tokens DROP COLUMN generation; ALTER TABLE students DROP COLUMN auth_generation; "
               "DROP TABLE student_emphasis")
