"""A friend buys a week (decision 2026-11-19): each counted friend moves the referrer's end date to 7 days past the
later of that date and today; an expired referrer is reopened for those 7 days through `record_payment`'s door (a $0
comp keyed `friend-week:<activation id>`, as the unlock reopens). An account with no end date (a founder, an unlocked one) has nothing to move. The third
friend still unlocks for good (0177).

`referral_activations.week_given_at` makes the week once per friend: `give_activation_months()` gives every week
not yet given in its scope (the friend's or referrer's own, or, from the billing role, everyone's), in the same pass
that unlocks, so the night gives a week the friend's own step left. Activations from before this migration are marked
given: their friends were counted under 0177's rule and earned no week.

Revision ID: 0184
Revises: 0183
"""
import importlib

from alembic import op

revision = "0184"
down_revision = "0183"

UP = """
ALTER TABLE referral_activations ADD COLUMN week_given_at timestamptz;
UPDATE referral_activations SET week_given_at = created_at;

CREATE OR REPLACE FUNCTION give_activation_months() RETURNS integer AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid; r record; w record; n integer := 0;
        ends date; st text; held uuid[];
BEGIN
    IF me IS NULL AND NOT pg_has_role(session_user, 'studybuddy_billing', 'MEMBER') THEN RETURN 0; END IF;
    -- Every referrer this pass may touch, locked once and in id order before either phase, so two passes never
    -- wait on each other (Codex pass 1); the FOR UPDATEs below then hold locks already taken. Both phases keep to
    -- the referrers held here: a friend counted meanwhile waits for the next pass (Codex pass 2).
    SELECT coalesce(array_agg(l.id), '{}') INTO held FROM (SELECT id FROM public.students
      WHERE state <> 'deleted' AND id IN (
            SELECT a.referrer FROM public.referral_activations a
             WHERE a.referrer IS NOT NULL AND a.week_given_at IS NULL
               AND (me IS NULL OR a.referrer = me OR a.friend = me)
            UNION
            SELECT a.referrer FROM public.referral_activations a
             WHERE a.referrer IS NOT NULL
               AND (me IS NULL OR a.referrer = me
                    OR a.referrer IN (SELECT b.referrer FROM public.referral_activations b WHERE b.friend = me))
             GROUP BY a.referrer HAVING count(*) >= 3)
      ORDER BY id FOR UPDATE) l;
    -- A week per counted friend, once (decision 2026-11-19), keyed by the activation's own id: the friend's id goes
    -- NULL when they delete their account, and 'week:<friend>' is already the friend's own free week (Codex pass 1).
    FOR w IN SELECT a.id, a.referrer FROM public.referral_activations a
              WHERE a.referrer = ANY(held) AND a.week_given_at IS NULL
                AND (me IS NULL OR a.referrer = me OR a.friend = me)
              ORDER BY a.referrer, a.id LOOP
        SELECT state, expires_on INTO st, ends FROM public.students
         WHERE id = w.referrer AND state <> 'deleted' FOR UPDATE;
        UPDATE public.referral_activations SET week_given_at = now() WHERE id = w.id AND week_given_at IS NULL;
        CONTINUE WHEN NOT FOUND OR st IS NULL OR ends IS NULL;
        IF st = 'expired' THEN
            PERFORM public.record_payment(w.referrer, 'friend-week:' || w.id, 0, 'comp', CURRENT_DATE + 7, NULL);
        ELSE
            UPDATE public.students SET expires_on = GREATEST(expires_on, CURRENT_DATE) + 7
             WHERE id = w.referrer AND unlocked_at IS NULL AND NOT founding;
        END IF;
        n := n + 1;
    END LOOP;
    FOR r IN SELECT a.referrer AS sid FROM public.referral_activations a
              WHERE a.referrer = ANY(held)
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
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    up = importlib.import_module("studybuddy_server.migrations.versions.0177_free_with_three_friends").UP
    op.execute(up[up.index("CREATE OR REPLACE FUNCTION give_activation_months"):
                  up.index("CREATE OR REPLACE FUNCTION expire_accounts")])
    op.execute("ALTER TABLE referral_activations DROP COLUMN week_given_at")
