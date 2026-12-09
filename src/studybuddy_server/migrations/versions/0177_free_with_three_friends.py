"""StudyBuddy is free: 7 days, then three activated friends keep it free (decision 2026-11-16).

Supersedes 0173's reward: three activated friends no longer earn a month each, they unlock the account with no end
date (`students.unlocked_at`), and expiry and purge pass over it as they pass over a founder. The third counted
friend writes the referrer's one stage-0 row, as 0173 wrote it, and `give_activation_months()` now unlocks: every
referrer with three or more counted friends, so referrers 0173 already counted three for are unlocked by the
night's pass. No money moves, so a referrer with a Stripe customer is unlocked too; only their owed stage-0 month
is left for Approve, since that is a Stripe credit they were promised.

A friend proves who they are with a Canvas login StudyBuddy proved with a token (0173), or with a school email: the
address Google verified at sign-in, at a domain ending in .edu, normalised by `school_email()`. `student_identities`
holds every Canvas login (proved or only named by the extension) and school email any account has ever held,
written by triggers; after deletion only a counted friend's and a pinned referrer's stay, naming no account; a friend counts only when none of theirs is their referrer's, a counted
friend's or a pinned referrer's, checked under a lock per identity. The referrer needs a proof of their own.

Revision ID: 0177
Revises: 0176
"""
import importlib

from alembic import op

revision = "0177"
down_revision = "0176"

UP = r"""
ALTER TABLE students ADD COLUMN unlocked_at timestamptz;

CREATE FUNCTION school_email(e text) RETURNS text AS $$
    SELECT CASE WHEN e ~ '^[^@\s]+@[^@\s]+$' AND lower(split_part(e, '@', 2)) ~ '^([a-z0-9-]+\.)+edu$'
                THEN regexp_replace(lower(split_part(e, '@', 1)), '\+.*$', '') || '@' || lower(split_part(e, '@', 2))
           END
$$ LANGUAGE sql IMMUTABLE SET search_path = public, pg_temp;

ALTER TABLE referral_activations ALTER COLUMN university_id DROP NOT NULL;
ALTER TABLE referral_activations ALTER COLUMN canvas_user_id DROP NOT NULL;
ALTER TABLE referral_activations ALTER COLUMN referrer_university_id DROP NOT NULL;
ALTER TABLE referral_activations ALTER COLUMN referrer_canvas_user_id DROP NOT NULL;
ALTER TABLE referral_activations ADD COLUMN school_email text UNIQUE;
ALTER TABLE referral_activations ADD COLUMN referrer_school_email text;
ALTER TABLE referral_activations ADD CONSTRAINT friend_proved
    CHECK ((university_id IS NOT NULL AND canvas_user_id IS NOT NULL) OR school_email IS NOT NULL);
ALTER TABLE referral_activations ADD CONSTRAINT referrer_proved
    CHECK ((referrer_university_id IS NOT NULL AND referrer_canvas_user_id IS NOT NULL)
           OR referrer_school_email IS NOT NULL);

-- Every identity an account has ever held (Codex passes 1-2, 2026-11-16): each Canvas login StudyBuddy's record named,
-- proved or not ('<university>:<canvas user>'), and each school email. Written by triggers, so no code path can
-- skip it; rows are added, flagged when counted or pinned, and removed or unnamed when the account is deleted. `counted` and `pinned` mark the identities of a counted friend and of a referrer with
-- counted friends: only those survive the account's deletion, naming no account (forget_student_identities).
CREATE TABLE student_identities (
    holder      uuid,          -- the account; not student_id: a door-only ledger, kept past deletion
    kind        text NOT NULL CHECK (kind IN ('canvas', 'email')),
    ident       text NOT NULL,
    counted     boolean NOT NULL DEFAULT false,
    pinned      boolean NOT NULL DEFAULT false,
    first_seen  timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX student_identities_once ON student_identities (holder, kind, ident);
CREATE INDEX student_identities_by_ident ON student_identities (kind, ident);
REVOKE ALL ON student_identities FROM PUBLIC, studybuddy_app;     -- read only through the SECURITY DEFINER doors

CREATE FUNCTION note_identity(p_student uuid, p_kind text, p_ident text) RETURNS void AS $$
BEGIN
    IF p_ident IS NULL THEN RETURN; END IF;
    -- The lock activate_friend takes on it: an identity gained while a count reads it waits (Codex pass 3).
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.identity:' || p_kind || ':' || p_ident, 0));
    INSERT INTO public.student_identities (holder, kind, ident, counted, pinned)
    SELECT p_student, p_kind, p_ident,
           EXISTS (SELECT 1 FROM public.referral_activations WHERE friend = p_student),
           EXISTS (SELECT 1 FROM public.referral_activations WHERE referrer = p_student)
    ON CONFLICT (holder, kind, ident) DO NOTHING;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION note_identity(uuid, text, text) FROM public;

-- A Canvas identity is written only where the user number is (Codex pass 3): link_canvas moves the school first,
-- and pairing the new school with the old number would record an identity nobody held.
CREATE FUNCTION note_student_identities() RETURNS trigger AS $$
BEGIN
    PERFORM public.note_identity(NEW.id, 'email', public.school_email(NEW.email));
    RETURN NULL;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE TRIGGER note_student_identities AFTER INSERT OR UPDATE OF email ON students
    FOR EACH ROW EXECUTE FUNCTION note_student_identities();

-- A deleted account takes its identities with it, except a counted friend's and a pinned referrer's, which the
-- once-ever rule needs and which then name no account (security review, 2026-11-16; the privacy page says so).
-- BEFORE, and from the ledger itself rather than the flags (Codex pass 4): the foreign key's SET NULL runs before an
-- AFTER trigger, and a flag written at count time can be stale.
CREATE FUNCTION forget_student_identities() RETURNS trigger AS $$
DECLARE was_friend boolean; was_referrer boolean;
BEGIN
    SELECT EXISTS (SELECT 1 FROM public.referral_activations WHERE friend = OLD.id),
           EXISTS (SELECT 1 FROM public.referral_activations WHERE referrer = OLD.id)
      INTO was_friend, was_referrer;
    DELETE FROM public.student_identities
     WHERE holder = OLD.id AND NOT (counted OR pinned OR was_friend OR was_referrer);
    UPDATE public.student_identities SET holder = NULL, counted = counted OR was_friend,
                                         pinned = pinned OR was_referrer
     WHERE holder = OLD.id;
    RETURN OLD;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE TRIGGER forget_student_identities BEFORE DELETE ON students
    FOR EACH ROW EXECUTE FUNCTION forget_student_identities();

CREATE FUNCTION note_secret_identities() RETURNS trigger AS $$
BEGIN
    IF NEW.canvas_user_id IS NOT NULL THEN
        PERFORM public.note_identity(NEW.student_id, 'canvas', s.university_id::text || ':' || NEW.canvas_user_id::text)
           FROM public.students s WHERE s.id = NEW.student_id AND s.university_id IS NOT NULL;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE TRIGGER note_secret_identities AFTER INSERT OR UPDATE OF canvas_user_id ON student_secrets
    FOR EACH ROW EXECUTE FUNCTION note_secret_identities();

-- What exists now: every account's school email and Canvas login, then what 0173's ledger holds, a deleted
-- friend's or referrer's under no account, and the flags.
INSERT INTO student_identities (holder, kind, ident)
SELECT id, 'email', public.school_email(email) FROM students WHERE public.school_email(email) IS NOT NULL
UNION
SELECT s.id, 'canvas', s.university_id::text || ':' || sec.canvas_user_id::text
  FROM students s JOIN student_secrets sec ON sec.student_id = s.id
 WHERE s.university_id IS NOT NULL AND sec.canvas_user_id IS NOT NULL
ON CONFLICT DO NOTHING;
INSERT INTO student_identities (holder, kind, ident, counted)
SELECT friend, 'canvas', university_id::text || ':' || canvas_user_id::text, true
  FROM referral_activations WHERE university_id IS NOT NULL AND canvas_user_id IS NOT NULL
ON CONFLICT DO NOTHING;
INSERT INTO student_identities (holder, kind, ident, pinned)
SELECT DISTINCT referrer, 'canvas', referrer_university_id::text || ':' || referrer_canvas_user_id::text, true
  FROM referral_activations WHERE referrer_university_id IS NOT NULL AND referrer_canvas_user_id IS NOT NULL
ON CONFLICT DO NOTHING;
UPDATE student_identities i SET counted = true
 WHERE EXISTS (SELECT 1 FROM referral_activations a WHERE a.friend = i.holder);
UPDATE student_identities i SET pinned = true
 WHERE EXISTS (SELECT 1 FROM referral_activations a WHERE a.referrer = i.holder);

-- Is any identity this student has ever held taken: their referrer's, or held by any other account (living or
-- deleted) that was counted as a friend or is a referrer with counted friends?
CREATE FUNCTION identity_taken(me uuid, ref uuid) RETURNS boolean AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.student_identities mine
          JOIN public.student_identities other ON other.kind = mine.kind AND other.ident = mine.ident
         WHERE mine.holder = me AND other.holder IS DISTINCT FROM me
           AND (other.holder = ref OR other.counted OR other.pinned
                OR EXISTS (SELECT 1 FROM public.referral_activations a
                            WHERE a.friend = other.holder OR a.referrer = other.holder)))
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION identity_taken(uuid, uuid) FROM public;

CREATE OR REPLACE FUNCTION activate_friend(me uuid) RETURNS boolean AS $$
DECLARE ref uuid; uni uuid; cu bigint; proved boolean; mail text; n integer;
        runi uuid; rcu bigint; rproved boolean; rmail text; x record;
BEGIN
    IF me IS NULL THEN RETURN false; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.activation:' || me, 0));
    IF EXISTS (SELECT 1 FROM public.referral_activations WHERE friend = me) THEN RETURN false; END IF;
    SELECT s.referred_by, s.university_id, sec.canvas_user_id, sec.canvas_token IS NOT NULL, public.school_email(s.email)
      INTO ref, uni, cu, proved, mail
      FROM public.students s LEFT JOIN public.student_secrets sec ON sec.student_id = s.id
     WHERE s.id = me AND s.state <> 'deleted';
    proved := coalesce(proved, false) AND uni IS NOT NULL AND cu IS NOT NULL;
    -- A proved Canvas login, or a school email Google verified (decision 2026-11-16).
    IF ref IS NULL OR ref = me OR NOT (proved OR mail IS NOT NULL) THEN RETURN false; END IF;
    IF (SELECT count(*) FROM public.milestones
         WHERE student_id = me AND name IN ('canvas_linked', 'first_work')) < 2 THEN
        RETURN false;
    END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || ref, 0));
    IF NOT EXISTS (SELECT 1 FROM public.students WHERE id = ref AND state <> 'deleted' AND NOT creator) THEN
        RETURN false;
    END IF;
    SELECT r.university_id, rs.canvas_user_id, rs.canvas_token IS NOT NULL, public.school_email(r.email)
      INTO runi, rcu, rproved, rmail
      FROM public.students r LEFT JOIN public.student_secrets rs ON rs.student_id = r.id WHERE r.id = ref;
    rproved := coalesce(rproved, false) AND runi IS NOT NULL AND rcu IS NOT NULL;
    IF NOT (rproved OR rmail IS NOT NULL) THEN RETURN false; END IF;
    -- Every identity this friend has held, locked in one order: two accounts sharing one, whatever their referrers,
    -- check and count one after the other (Codex pass 2), and the second reads the first's count.
    -- The friend's and the referrer's together (Codex pass 3: a referrer pinned meanwhile), in a loop so the order
    -- is the ORDER BY's and not the planner's.
    FOR x IN SELECT DISTINCT kind, ident FROM public.student_identities WHERE holder IN (me, ref)
              ORDER BY kind, ident LOOP
        PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.identity:' || x.kind || ':' || x.ident, 0));
    END LOOP;
    IF public.identity_taken(me, ref) THEN RETURN false; END IF;
    INSERT INTO public.referral_activations (friend, referrer, university_id, canvas_user_id, school_email,
                                             referrer_university_id, referrer_canvas_user_id, referrer_school_email)
    VALUES (me, ref, CASE WHEN proved THEN uni END, CASE WHEN proved THEN cu END, mail,
            CASE WHEN rproved THEN runi END, CASE WHEN rproved THEN rcu END, rmail)
    ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    UPDATE public.student_identities SET counted = true WHERE holder = me AND NOT counted;
    UPDATE public.student_identities SET pinned = true WHERE holder = ref AND NOT pinned;
    SELECT count(*) INTO n FROM public.referral_activations WHERE referrer = ref;
    -- The third friend unlocks StudyBuddy for good; there is no fourth reward (decision 2026-11-16).
    IF n = 3 THEN
        INSERT INTO public.referrals (student_id, referred_student_id, session_id, stage, kind, amount_cents)
        VALUES (ref, me, 'activation:' || me, 0, 'month', 499) ON CONFLICT DO NOTHING;
    END IF;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION waiting_friends() RETURNS SETOF uuid AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
BEGIN
    IF me IS NULL AND NOT pg_has_role(session_user, 'studybuddy_billing', 'MEMBER') THEN RETURN; END IF;
    RETURN QUERY SELECT s.id FROM public.students s
      LEFT JOIN public.student_secrets fs ON fs.student_id = s.id
      JOIN public.students r ON r.id = s.referred_by AND r.state <> 'deleted' AND NOT r.creator
      LEFT JOIN public.student_secrets rs ON rs.student_id = r.id
      WHERE (me IS NULL OR s.referred_by = me) AND s.state <> 'deleted' AND s.id <> r.id
        AND (fs.canvas_token IS NOT NULL OR public.school_email(s.email) IS NOT NULL)
        AND (rs.canvas_token IS NOT NULL OR public.school_email(r.email) IS NOT NULL)
        AND NOT EXISTS (SELECT 1 FROM public.referral_activations a WHERE a.friend = s.id)
        AND NOT public.identity_taken(s.id, r.id)
        AND (SELECT count(*) FROM public.milestones m
              WHERE m.student_id = s.id AND m.name IN ('canvas_linked', 'first_work')) = 2
      ORDER BY s.id;
END $$ LANGUAGE plpgsql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

-- Three counted friends unlock the referrer for good, in a transaction of its own after the friend's (0173's
-- reason: two students who referred each other must not deadlock a submission). A read-only account opens again
-- through record_payment's door. In a student's scope: the referrers of activations that name them; from the
-- billing role: every referrer still locked, which is also how referrers 0173 counted three for are unlocked.
CREATE OR REPLACE FUNCTION give_activation_months() RETURNS integer AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid; r record; n integer := 0;
BEGIN
    IF me IS NULL AND NOT pg_has_role(session_user, 'studybuddy_billing', 'MEMBER') THEN RETURN 0; END IF;
    FOR r IN SELECT a.referrer AS sid FROM public.referral_activations a
              WHERE a.referrer IS NOT NULL
                AND (me IS NULL OR a.referrer = me
                     OR a.referrer IN (SELECT b.referrer FROM public.referral_activations b WHERE b.friend = me))
              GROUP BY a.referrer HAVING count(*) >= 3 ORDER BY a.referrer LOOP
        PERFORM 1 FROM public.students WHERE id = r.sid AND state <> 'deleted' FOR UPDATE;
        UPDATE public.students SET unlocked_at = now() WHERE id = r.sid AND unlocked_at IS NULL AND state <> 'deleted';
        CONTINUE WHEN NOT FOUND;
        IF (SELECT state FROM public.students WHERE id = r.sid) = 'expired' THEN
            PERFORM public.record_payment(r.sid, 'unlock:' || r.sid, 0, 'comp', CURRENT_DATE + 31, NULL);
        END IF;
        -- The unlock is the reward. A Stripe customer's owed month stays for Approve: it is a credit they were promised.
        UPDATE public.referrals SET status = 'paid', paid_at = now()
         WHERE student_id = r.sid AND stage = 0 AND kind = 'month' AND status = 'owed'
           AND NOT EXISTS (SELECT 1 FROM public.stripe_customers c WHERE c.student_id = r.sid);
        n := n + 1;
    END LOOP;
    RETURN n;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION expire_accounts(p_today date) RETURNS integer AS $$
    WITH e AS (UPDATE public.students SET state = 'expired'
               WHERE state = 'active' AND NOT founding AND unlocked_at IS NULL
                 AND expires_on IS NOT NULL AND expires_on < p_today
               RETURNING 1)
    SELECT count(*)::integer FROM e
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
"""

DOWN_CHECK = """
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM referral_activations
                WHERE canvas_user_id IS NULL OR referrer_canvas_user_id IS NULL
                   OR school_email IS NOT NULL OR referrer_school_email IS NOT NULL)
       OR EXISTS (SELECT 1 FROM student_identities WHERE counted OR pinned)
       OR EXISTS (SELECT 1 FROM students WHERE unlocked_at IS NOT NULL) THEN
        RAISE EXCEPTION '0177 holds email-proved friends or unlocked accounts; downgrading would lose them';
    END IF;
END $$"""


def _purge(held: str) -> str:
    m = importlib.import_module("studybuddy_server.migrations.versions.0173_three_friends_a_month")
    return m.PURGE.replace(m.HELD, held)


UNLOCKED = "AND unlocked_at IS NULL "


def _of_0173(start: str, end: str) -> str:
    """0173's definitions from `start` up to `end`, as CREATE OR REPLACE: what the downgrade puts back."""
    up = importlib.import_module("studybuddy_server.migrations.versions.0173_three_friends_a_month").UP
    return up[up.index(start):up.index(end)].replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")


def upgrade() -> None:
    op.execute(UP)
    m = importlib.import_module("studybuddy_server.migrations.versions.0173_three_friends_a_month")
    op.execute(_purge(UNLOCKED + m.HELD))


def downgrade() -> None:
    op.execute(DOWN_CHECK)
    m = importlib.import_module("studybuddy_server.migrations.versions.0173_three_friends_a_month")
    op.execute(m.PURGE)
    op.execute(importlib.import_module("studybuddy_server.migrations.versions.0166_studybuddy_is_paid").SWEEP
               [:importlib.import_module("studybuddy_server.migrations.versions.0166_studybuddy_is_paid").SWEEP
                .index("CREATE OR REPLACE FUNCTION purge_accounts")])
    op.execute(_of_0173("CREATE FUNCTION activate_friend", "REVOKE ALL ON FUNCTION activate_friend"))
    op.execute(_of_0173("CREATE FUNCTION waiting_friends", "REVOKE ALL ON FUNCTION waiting_friends"))
    op.execute(_of_0173("CREATE FUNCTION give_activation_months", "REVOKE ALL ON FUNCTION give_activation_months"))
    op.execute("""
DROP TRIGGER note_student_identities ON students; DROP TRIGGER note_secret_identities ON student_secrets;
DROP TRIGGER forget_student_identities ON students;
DROP FUNCTION note_student_identities(); DROP FUNCTION note_secret_identities(); DROP FUNCTION forget_student_identities();
DROP FUNCTION identity_taken(uuid, uuid); DROP FUNCTION note_identity(uuid, text, text);
DROP TABLE student_identities;
ALTER TABLE referral_activations DROP CONSTRAINT friend_proved, DROP CONSTRAINT referrer_proved,
    DROP COLUMN school_email, DROP COLUMN referrer_school_email;
ALTER TABLE referral_activations ALTER COLUMN university_id SET NOT NULL,
    ALTER COLUMN canvas_user_id SET NOT NULL, ALTER COLUMN referrer_university_id SET NOT NULL,
    ALTER COLUMN referrer_canvas_user_id SET NOT NULL;
DROP FUNCTION school_email(text);
ALTER TABLE students DROP COLUMN unlocked_at;
""")
