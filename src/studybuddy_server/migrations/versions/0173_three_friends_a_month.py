"""Three activated friends earn a free month (decision 2026-11-14).

A referred friend is activated when they have linked Canvas and their agent's first piece of school work was
accepted (milestones `canvas_linked` and `first_work`), on a Canvas login StudyBuddy proved with a token: the Chrome
extension's unchecked user id never counts. `record_activation()` runs in the friend's own scope and
counts them once in `referral_activations`, pinning their login and the referrer's own (`canvas_login_free` keeps a
token link from moving a referrer onto a counted login), keyed on their Canvas login (school and Canvas user), which counts
once ever: a second account on the same login counts for nobody, and so does the referrer's own login, nor anyone a
creator referred. An earned reward outlives the friend it names: `referrals.referred_student_id` becomes ON DELETE
SET NULL, so a deleted or purged friend no longer takes the referrer's month with them. Every third activated friend writes the referrer one owed month at stage 0, which `refund_referrals`
and `reverse_invoice` never reach (both take stage > 0 or an invoice), and which `approve_month` now gives.

A friend's payment earns a student referrer nothing any more: 0170's record_payment with its month tail cut.
Creator cash is unchanged. Rewards already owed stay owed.

Revision ID: 0173
Revises: 0172
"""
import importlib

from alembic import op

revision = "0173"
down_revision = "0172"

# The student tail of 0170's record_payment: from its count of a friend's charges to the end of the function.
TAIL = ("    SELECT count(*) INTO paid_n FROM public.payments\n"
        "     WHERE student_id = p_student AND amount_cents > 0 AND product IN ('first_month', 'renewal');\n")
END = "END $$ LANGUAGE plpgsql SECURITY DEFINER"


def _record_payment(cut: bool) -> str:
    """0170's record_payment, its CREATE through its GRANT, as a CREATE OR REPLACE; with `cut`, a student
    referrer's month tail replaced by a plain return."""
    up = importlib.import_module("studybuddy_server.migrations.versions.0170_creator_commission").UP
    body = up[up.index("CREATE FUNCTION record_payment"):]
    body = body[:body.index("TO studybuddy_billing;") + len("TO studybuddy_billing;")]
    body = body.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
    if cut:
        start = body.index(TAIL)
        assert body.count(TAIL) == 1, "0170's student tail is not where 0173 expects it"
        body = (body[:start] + "    -- A student referrer earns from a friend's activation, never their payment (decision 2026-11-14).\n"
                "    RETURN true;\n" + body[body.index(END, start):])
    return body


def _approve_month(stage: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION approve_month(p_referral uuid) RETURNS date AS $$
DECLARE who uuid; ends date; until date;
BEGIN
    SELECT student_id INTO who FROM public.referrals WHERE id = p_referral;
    IF who IS NULL THEN RETURN NULL; END IF;
    -- The student row first, then the reward: the order record_payment takes.
    SELECT expires_on INTO ends FROM public.students WHERE id = who AND state <> 'deleted' FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    PERFORM 1 FROM public.referrals
      WHERE id = p_referral AND status = 'owed' AND kind = 'month' AND {stage} FOR UPDATE;
    IF NOT FOUND THEN RETURN NULL; END IF;
    until := GREATEST(coalesce(ends, CURRENT_DATE), CURRENT_DATE) + 31;
    PERFORM public.record_payment(who, 'reward:' || p_referral, 0, 'comp', until, NULL);
    UPDATE public.referrals SET status = 'paid', paid_at = now() WHERE id = p_referral;
    RETURN until;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


UP = """
CREATE TABLE referral_activations (
    id             uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    -- SET NULL, not CASCADE: a deleted account's Canvas login has still been counted, once ever.
    friend         uuid UNIQUE REFERENCES students(id) ON DELETE SET NULL,
    referrer       uuid REFERENCES students(id) ON DELETE SET NULL,
    university_id  uuid NOT NULL REFERENCES universities(id),
    canvas_user_id bigint NOT NULL,
    -- The referrer's own proved login when this friend was counted: pinned to them while they have counted friends.
    referrer_university_id  uuid NOT NULL REFERENCES universities(id),
    referrer_canvas_user_id bigint NOT NULL,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (university_id, canvas_user_id)
);
CREATE INDEX referral_activations_by_referrer_login ON referral_activations (referrer_university_id, referrer_canvas_user_id);
CREATE INDEX referral_activations_by_referrer ON referral_activations (referrer);
REVOKE ALL ON referral_activations FROM PUBLIC, studybuddy_app;

-- The friend's own door, in their scope: true the one time they are counted. Called in the same transaction as the
-- milestone that completes it, so a failure rolls the milestone back and the next try counts them.
CREATE FUNCTION activate_friend(me uuid) RETURNS boolean AS $$
DECLARE ref uuid; uni uuid; cu bigint; n integer; runi uuid; rcu bigint;
BEGIN
    IF me IS NULL THEN RETURN false; END IF;
    -- One friend at a time, before anything is read: the Canvas link and the first work can commit together, and
    -- whichever takes this second sees the other's milestone once the first has committed (Codex, 2026-11-14).
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.activation:' || me, 0));
    -- Only a Canvas login StudyBuddy proved: a token checked against that school's Canvas (link_canvas). The
    -- extension's listing names its own Canvas user unchecked, so it never counts (security review, 2026-11-14).
    SELECT s.referred_by, s.university_id, sec.canvas_user_id INTO ref, uni, cu
      FROM public.students s JOIN public.student_secrets sec ON sec.student_id = s.id
     WHERE s.id = me AND s.state <> 'deleted' AND sec.canvas_token IS NOT NULL;
    IF ref IS NULL OR ref = me OR uni IS NULL OR cu IS NULL THEN RETURN false; END IF;
    IF (SELECT count(*) FROM public.milestones
         WHERE student_id = me AND name IN ('canvas_linked', 'first_work')) < 2 THEN
        RETURN false;
    END IF;
    -- The referrer's own lock, the one purge_accounts takes before deleting them: one referrer's friends are counted
    -- one at a time, and a purge and a first count cannot pass each other. Whichever comes second reads after the
    -- first has committed: a purged referrer is gone below, and a counted one is kept by the purge (Codex pass 2).
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || ref, 0));
    -- A creator is paid in cash on paying students and earns no months (decision 2026-11-10, unchanged).
    IF NOT EXISTS (SELECT 1 FROM public.students WHERE id = ref AND state <> 'deleted' AND NOT creator) THEN
        RETURN false;
    END IF;
    -- Never the referrer themself: the referrer must have proved a Canvas login of their own, and the friend's is
    -- another. Without that, one person could hold an unlinked referrer and count their own login on a second
    -- account (Codex pass 3). (A shared card cannot be seen here: a friend has usually paid nothing when they
    -- activate, and a customer has one owner. The proved logins are the wall.)
    SELECT r.university_id, rs.canvas_user_id INTO runi, rcu
      FROM public.students r JOIN public.student_secrets rs ON rs.student_id = r.id
     WHERE r.id = ref AND rs.canvas_token IS NOT NULL;
    IF runi IS NULL OR rcu IS NULL OR (runi = uni AND rcu = cu) THEN RETURN false; END IF;
    -- Nor a login pinned as another living referrer's own (Codex pass 4: a login is one person's, once). Their own
    -- pin, from friends of theirs counted first, is theirs and no bar (Codex pass 6).
    IF EXISTS (SELECT 1 FROM public.referral_activations a
                WHERE a.referrer_university_id = uni AND a.referrer_canvas_user_id = cu
                  AND a.referrer IS NOT NULL AND a.referrer <> me) THEN
        RETURN false;
    END IF;
    INSERT INTO public.referral_activations (friend, referrer, university_id, canvas_user_id,
                                             referrer_university_id, referrer_canvas_user_id)
    VALUES (me, ref, uni, cu, runi, rcu) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    SELECT count(*) INTO n FROM public.referral_activations WHERE referrer = ref;
    IF n % 3 = 0 THEN
        INSERT INTO public.referrals (student_id, referred_student_id, session_id, stage, kind, amount_cents)
        VALUES (ref, me, 'activation:' || me, 0, 'month', 499) ON CONFLICT DO NOTHING;
    END IF;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION activate_friend(uuid) FROM public;

CREATE FUNCTION record_activation() RETURNS boolean AS $$
    SELECT public.activate_friend(nullif(current_setting('studybuddy.student_id', true), '')::uuid)
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION record_activation() FROM public;
GRANT EXECUTE ON FUNCTION record_activation() TO studybuddy_app;

-- Friends who did their part before their referrer proved a Canvas login, counted once the referrer has (Codex
-- pass 5): listed in the referrer's scope at their link, or for every referrer by the billing role's nightly pass,
-- and each counted in a transaction of its own, never several in one: one transaction holding friends' locks
-- while it waits on another's would deadlock with that friend's own submit (Codex pass 6).
CREATE FUNCTION waiting_friends() RETURNS SETOF uuid AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
BEGIN
    IF me IS NULL AND NOT pg_has_role(session_user, 'studybuddy_billing', 'MEMBER') THEN RETURN; END IF;
    -- Only friends who can still count: activate_friend's lasting refusals are left out here, or a creator's or
    -- an unlinked referrer's friends would be tried again at every link and every night (Codex pass 7).
    RETURN QUERY SELECT s.id FROM public.students s
      JOIN public.student_secrets fs ON fs.student_id = s.id AND fs.canvas_token IS NOT NULL
      JOIN public.students r ON r.id = s.referred_by AND r.state <> 'deleted' AND NOT r.creator
      JOIN public.student_secrets rs ON rs.student_id = r.id AND rs.canvas_token IS NOT NULL
      WHERE (me IS NULL OR s.referred_by = me) AND s.state <> 'deleted' AND s.id <> r.id
        AND NOT (s.university_id = r.university_id AND fs.canvas_user_id = rs.canvas_user_id)
        AND NOT EXISTS (SELECT 1 FROM public.referral_activations a WHERE a.friend = s.id)
        AND NOT EXISTS (SELECT 1 FROM public.referral_activations a
                         WHERE a.university_id = s.university_id AND a.canvas_user_id = fs.canvas_user_id)
        AND (SELECT count(*) FROM public.milestones m
              WHERE m.student_id = s.id AND m.name IN ('canvas_linked', 'first_work')) = 2
      ORDER BY s.id;
END $$ LANGUAGE plpgsql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION waiting_friends() FROM public;
GRANT EXECUTE ON FUNCTION waiting_friends() TO studybuddy_app, studybuddy_billing;

CREATE FUNCTION count_waiting_friend(p_friend uuid) RETURNS boolean AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
BEGIN
    IF me IS NULL AND NOT pg_has_role(session_user, 'studybuddy_billing', 'MEMBER') THEN RETURN false; END IF;
    IF me IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.students WHERE id = p_friend AND referred_by = me) THEN
        RETURN false;
    END IF;
    RETURN public.activate_friend(p_friend);
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION count_waiting_friend(uuid) FROM public;
GRANT EXECUTE ON FUNCTION count_waiting_friend(uuid) TO studybuddy_app, studybuddy_billing;

-- May this student bind this proved Canvas login? Called by the token link (canvas_link.link_canvas) in the
-- student's own scope, under the lock counting takes on a referrer, before the login is stored (Codex pass 4: a
-- referrer relinked to a login already counted as their friend). False when the login is pinned to another living
-- account, as a counted friend's or as a referrer's own, or when this student has counted friends and the login is
-- not the one pinned to them. A deleted account's pin is released: whoever returns may link it, and it is not
-- counted again.
CREATE FUNCTION canvas_login_free(p_university uuid, p_canvas_user bigint) RETURNS boolean AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
BEGIN
    IF me IS NULL THEN RETURN false; END IF;
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || me, 0));
    RETURN NOT EXISTS (
        SELECT 1 FROM public.referral_activations a
         WHERE (a.university_id = p_university AND a.canvas_user_id = p_canvas_user
                AND a.friend IS NOT NULL AND a.friend <> me)
            OR (a.referrer_university_id = p_university AND a.referrer_canvas_user_id = p_canvas_user
                AND a.referrer IS NOT NULL AND a.referrer <> me)
            OR (a.referrer = me AND NOT (a.referrer_university_id = p_university
                                         AND a.referrer_canvas_user_id = p_canvas_user)));
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION canvas_login_free(uuid, bigint) FROM public;
GRANT EXECUTE ON FUNCTION canvas_login_free(uuid, bigint) TO studybuddy_app;

-- A month three friends earned, given to a referrer Stripe has never billed, reopening a read-only account: no money
-- moves. One with a Stripe customer may be subscribed, so their month waits for Approve's Stripe credit; a founder,
-- comped for good, has nothing to be given (decision 2026-11-14). Its own transaction, after the friend's has
-- committed, never inside it: giving locks the referrer's row, and two students who referred each other would
-- deadlock and roll back a submission (Codex pass 3). In a student's scope it gives what that friend completed;
-- the billing role's nightly pass gives every month still waiting.
-- In a student's scope it gives what that student completed as a friend, or earned as a referrer.
CREATE FUNCTION give_activation_months() RETURNS integer AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid; r record; n integer := 0;
BEGIN
    IF me IS NULL AND NOT pg_has_role(session_user, 'studybuddy_billing', 'MEMBER') THEN RETURN 0; END IF;
    FOR r IN SELECT x.id, x.student_id FROM public.referrals x
              WHERE x.stage = 0 AND x.kind = 'month' AND x.status = 'owed'
                AND (me IS NULL OR x.referred_student_id = me OR x.student_id = me)
              ORDER BY x.student_id, x.created_at LOOP
        -- The referrer's row first, the lock a payment takes, and only then is never-billed read: a checkout
        -- committing in between is seen here, and its month is left for Approve's Stripe credit (Codex pass 4).
        PERFORM 1 FROM public.students WHERE id = r.student_id FOR UPDATE;
        CONTINUE WHEN EXISTS (SELECT 1 FROM public.stripe_customers c WHERE c.student_id = r.student_id)
                   OR (SELECT founding FROM public.students WHERE id = r.student_id);
        IF public.approve_month(r.id) IS NOT NULL THEN n := n + 1; END IF;
    END LOOP;
    RETURN n;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION give_activation_months() FROM public;
GRANT EXECUTE ON FUNCTION give_activation_months() TO studybuddy_app, studybuddy_billing;

-- A step toward activation, in the student's own scope: its milestone once, and the activation tried every time,
-- since a friend can become eligible after both milestones exist (a token proved after an extension link; Codex
-- pass 2). The ledger counts a friend once, so trying again is safe.
CREATE FUNCTION record_activation_step(p_name text) RETURNS boolean AS $$
BEGIN
    IF p_name NOT IN ('canvas_linked', 'first_work') THEN
        RAISE EXCEPTION 'not an activation step: %', p_name;
    END IF;
    PERFORM public.record_milestone(nullif(current_setting('studybuddy.student_id', true), '')::uuid, p_name);
    RETURN public.record_activation();
END $$ LANGUAGE plpgsql SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION record_activation_step(text) FROM public;
GRANT EXECUTE ON FUNCTION record_activation_step(text) TO studybuddy_app;
"""


def _owed_referrals(friend_join: str, friend_email: str) -> str:
    """0170's owed_referrals, its CREATE through its GRANT, with the friend's join and email given."""
    up = importlib.import_module("studybuddy_server.migrations.versions.0170_creator_commission").UP
    body = up[up.index("CREATE FUNCTION owed_referrals()"):]
    body = body[:body.index("TO studybuddy_billing;") + len("TO studybuddy_billing;")]
    body = body.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1)
    assert body.count("    JOIN public.students t ON") == 1 and body.count(", t.email,") == 1
    return (body.replace("    JOIN public.students t ON", f"    {friend_join} public.students t ON")
                .replace(", t.email,", f", {friend_email},"))


# 0166's purge, holding an expired account that has at least one counted friend (decision 2026-11-14, point 6), in
# the candidates and again in the locked delete.
HELD = "AND NOT EXISTS (SELECT 1 FROM public.referral_activations a WHERE a.referrer = students.id)"
PURGE = f"""
CREATE OR REPLACE FUNCTION purge_accounts(p_today date) RETURNS integer AS $$
DECLARE ids uuid[]; n integer;
BEGIN
    SELECT coalesce(array_agg(id ORDER BY id), '{{}}') INTO ids FROM public.students
    WHERE state = 'expired' AND NOT founding AND expires_on IS NOT NULL AND expires_on < p_today - 30
      {HELD};
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || CAST(x AS text), 0))
    FROM unnest(ids) WITH ORDINALITY AS u(x, o) ORDER BY o;
    WITH d AS (DELETE FROM public.students
               WHERE id = ANY(ids) AND state = 'expired' AND NOT founding AND expires_on IS NOT NULL
                 AND expires_on < p_today - 30 {HELD}
               RETURNING 1)
    SELECT count(*)::integer INTO n FROM d;
    RETURN n;
END
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


FRIEND_KEPT = """
ALTER TABLE referrals DROP CONSTRAINT referrals_referred_student_id_fkey;
ALTER TABLE referrals ALTER COLUMN referred_student_id DROP NOT NULL;
ALTER TABLE referrals ADD CONSTRAINT referrals_referred_student_id_fkey
    FOREIGN KEY (referred_student_id) REFERENCES students(id) ON DELETE SET NULL;
"""


def upgrade() -> None:
    op.execute(UP)
    op.execute(FRIEND_KEPT)
    op.execute(PURGE)
    op.execute(_owed_referrals("LEFT JOIN", "coalesce(t.email, '(account deleted)')"))
    op.execute(_record_payment(cut=True))
    op.execute(_approve_month("stage >= 0"))


def downgrade() -> None:
    # Refuse rather than destroy: an earned month is owed, and the activations are the once-ever Canvas ledger.
    op.execute("""
DO $$ BEGIN
    IF EXISTS (SELECT 1 FROM referral_activations) OR EXISTS (SELECT 1 FROM referrals WHERE stage = 0) THEN
        RAISE EXCEPTION '0173 holds counted friends or earned months; downgrading would lose them';
    END IF;
    IF EXISTS (SELECT 1 FROM referrals WHERE referred_student_id IS NULL) THEN
        RAISE EXCEPTION '0173 kept rewards whose friend was deleted; downgrading would lose them';
    END IF;
END $$""")
    op.execute(_owed_referrals("JOIN", "t.email"))
    op.execute(importlib.import_module("studybuddy_server.migrations.versions.0166_studybuddy_is_paid").SWEEP)
    op.execute("""
ALTER TABLE referrals DROP CONSTRAINT referrals_referred_student_id_fkey;
ALTER TABLE referrals ALTER COLUMN referred_student_id SET NOT NULL;
ALTER TABLE referrals ADD CONSTRAINT referrals_referred_student_id_fkey
    FOREIGN KEY (referred_student_id) REFERENCES students(id) ON DELETE CASCADE;
""")
    op.execute(_approve_month("stage > 0"))
    op.execute(_record_payment(cut=False))
    op.execute("DROP FUNCTION canvas_login_free(uuid, bigint); DROP FUNCTION give_activation_months(); "
               "DROP FUNCTION record_activation_step(text); DROP FUNCTION count_waiting_friend(uuid); "
               "DROP FUNCTION waiting_friends(); "
               "DROP FUNCTION record_activation(); DROP FUNCTION activate_friend(uuid); "
               "DROP TABLE referral_activations")
