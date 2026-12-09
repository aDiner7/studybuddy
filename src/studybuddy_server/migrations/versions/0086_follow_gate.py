"""The follow gate (plan 00-inbox/2026-10-03-follow-gate-plan.md).

Access is kept while the student's Instagram handle is in Ari's follower
list, which he uploads from Instagram's own export. Everything changes at an
upload, never on a timer. A file applied once is refused, but whether a new
file is a fresh download is the admin's word, ticked on the confirm page: an
old export ticked as fresh can still revoke someone who has followed since.

`preferences.instagram`: the handle the student gave, lowercased, no `@`.
`follow_status`: a student warned they are not on the list, the date they
have until, and when access was revoked. `follower_imports`: an uploaded
list, pending until applied; only the latest applied list's handles are kept,
and every applied file's hash, so an old export is never applied twice.
`unfollowed` is a new account state; every door that admits 'active' and
'waitlist' already leaves it out, so the account is read-only as an expired
one is, and the night does not run for it.

Doors: `follower_last_count`, `follower_import`, `follow_apply` and
`follow_release` (turn the gate off: restore everyone) are the billing role's, as the admin doors are (0060). The web role reads a
student's own `follow_status` row and writes none.

Revision ID: 0086
Revises: 0085
"""
from alembic import op

revision = "0086"
down_revision = "0085"

ACTIONS = "'comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast', 'approve', 'path_on', 'path_off', 'followers'"

UP = f"""
ALTER TABLE students DROP CONSTRAINT students_state_check;
ALTER TABLE students ADD CONSTRAINT students_state_check
    CHECK (state IN ('waitlist', 'active', 'expired', 'deleted', 'unfollowed'));

ALTER TABLE preferences ADD COLUMN instagram text CHECK (instagram ~ '^[a-z0-9._]{{1,30}}$');

CREATE TABLE follow_status (
    student_id  uuid PRIMARY KEY REFERENCES students (id) ON DELETE CASCADE,
    deadline    date NOT NULL,
    warn_batch  uuid NOT NULL,             -- the warning's Inbox message, taken down once they follow
    warned_at   timestamptz NOT NULL DEFAULT now(),
    revoked_at  timestamptz,
    revoke_batch uuid                      -- the revocation's message, taken down on restore or release
);
CREATE TABLE follower_imports (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    at          timestamptz NOT NULL DEFAULT now(),
    handles     text[] NOT NULL,           -- emptied once a newer list is applied: only the latest is read
    file_hash   text NOT NULL,             -- the uploaded file's sha256: a file applied once is refused after
    preview     jsonb,                     -- what the preview showed, by student: applying does that and no more
    applied_at  timestamptz
);
-- A student's own row is theirs to read, as messages are (0053); only the doors below write it.
SELECT private_table('follow_status');
REVOKE ALL ON follow_status, follower_imports FROM studybuddy_app;
GRANT SELECT ON follow_status TO studybuddy_app;

ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check;
ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ({ACTIONS}));

-- Only the gate reopens what the gate closed (Ari, 2026-10-03, after Codex pass 2): a Stripe renewal or any other
-- path that sets an `unfollowed` account active leaves it unfollowed. The payment is still recorded, so Stripe sees
-- no error. An upload's restore, Restore everyone and the admin's Give time say so with studybuddy.follow_reopen.
CREATE FUNCTION follow_keep_closed() RETURNS trigger AS $$
BEGIN
    IF OLD.state = 'unfollowed' AND NEW.state IN ('active', 'waitlist')
       AND coalesce(current_setting('studybuddy.follow_reopen', true), '') <> 'on' THEN
        NEW.state := 'unfollowed';
    END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql SET search_path = public, pg_temp;
CREATE TRIGGER follow_keep_closed BEFORE UPDATE OF state ON students
    FOR EACH ROW EXECUTE FUNCTION follow_keep_closed();

CREATE FUNCTION follower_last_count() RETURNS integer AS $$
    -- The one applied list that still holds its handles: applying empties the others first, so there is no
    -- tie to break between lists applied in one transaction (review, 2026-10-03).
    SELECT coalesce((SELECT cardinality(handles) FROM public.follower_imports
                      WHERE applied_at IS NOT NULL AND cardinality(handles) > 0), 0)
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;

-- Staging and applying take one lock, so two uploads never interleave (review, 2026-10-03).
-- Refused: a file applied before (an old export would revoke anyone who has followed since), and a list
-- under half the last one applied (most likely the wrong file). Nothing is held when refused.
CREATE FUNCTION follower_import(p_handles text[], p_hash text) RETURNS uuid AS $$
DECLARE
    last integer;
    id uuid;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('studybuddy.follow_gate'));
    last := public.follower_last_count();
    IF EXISTS (SELECT 1 FROM public.follower_imports i WHERE i.file_hash = p_hash AND i.applied_at IS NOT NULL) THEN
        RAISE EXCEPTION 'already applied: this file was applied before; download a fresh export';
    END IF;
    IF cardinality(p_handles) * 2 < last THEN
        RAISE EXCEPTION 'too small: % followers against % last time', cardinality(p_handles), last;
    END IF;
    DELETE FROM public.follower_imports WHERE applied_at IS NULL;      -- one pending list at a time
    INSERT INTO public.follower_imports (handles, file_hash) VALUES (p_handles, p_hash)
    RETURNING follower_imports.id INTO id;
    RETURN id;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- What an upload does to each account, as the plan's table has it. With p_dry,
-- the outcomes only, kept on the import as its preview. Without p_dry, only what the preview showed and
-- still holds is done: an account that changed since, or appeared since, waits for the next upload
-- (review, 2026-10-03). Texts carry {{date}} for the student's deadline.
CREATE FUNCTION follow_apply(p_import uuid, p_today date, p_exempt text[], p_dry boolean,
                             p_warn text, p_revoke text, p_restore text)
RETURNS TABLE (student_id uuid, outcome text) AS $$
DECLARE
    h text[];
    pv jsonb;
    seen jsonb := '{{}}';
    r record;
    b uuid;
    ig text;
    listed boolean;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('studybuddy.follow_gate'));
    SELECT i.handles, i.preview INTO h, pv FROM public.follower_imports i
     WHERE i.id = p_import AND i.applied_at IS NULL FOR UPDATE;
    IF NOT FOUND THEN RAISE EXCEPTION 'no such pending import'; END IF;
    IF NOT p_dry AND pv IS NULL THEN RAISE EXCEPTION 'no preview: check the list first'; END IF;
    IF cardinality(h) * 2 < public.follower_last_count() THEN
        RAISE EXCEPTION 'too small: % followers against % last time', cardinality(h), public.follower_last_count();
    END IF;
    FOR r IN
        SELECT s.id, s.state, f.deadline, f.warn_batch, f.revoke_batch
          FROM public.students s
          LEFT JOIN public.follow_status f ON f.student_id = s.id
         WHERE s.state IN ('active', 'waitlist', 'unfollowed') AND NOT (lower(s.email) = ANY (p_exempt))
         ORDER BY s.id
           FOR UPDATE OF s          -- a state written meanwhile waits, and is not overwritten
    LOOP
        -- The handle is read now, under its row's lock: a Settings save committed since the loop began is
        -- seen, and one still to come waits for this upload (review, 2026-10-03).
        SELECT p.instagram INTO ig FROM public.preferences p WHERE p.student_id = r.id FOR UPDATE;
        listed := ig IS NOT NULL AND ig = ANY (h);
        student_id := r.id;
        outcome := CASE
            WHEN listed AND r.state = 'unfollowed' THEN 'restored'
            WHEN listed AND r.deadline IS NOT NULL THEN 'cleared'
            WHEN NOT listed AND r.state <> 'unfollowed' AND r.deadline IS NULL THEN 'warned'
            WHEN NOT listed AND r.state <> 'unfollowed' AND r.deadline < p_today THEN 'revoked'
        END;
        CONTINUE WHEN outcome IS NULL;
        IF p_dry THEN
            seen := seen || jsonb_build_object(r.id::text, outcome);
        ELSIF pv ->> r.id::text IS DISTINCT FROM outcome THEN
            CONTINUE;
        END IF;
        IF NOT p_dry THEN
            IF outcome = 'warned' THEN
                b := gen_random_uuid();
                INSERT INTO public.follow_status (student_id, deadline, warn_batch) VALUES (r.id, p_today + 7, b);
                INSERT INTO public.messages (student_id, batch, body, expires_at)
                VALUES (r.id, b, replace(p_warn, '{{date}}', to_char(p_today + 7, 'FMDay, FMMonth FMDD')),
                        (p_today + 8)::timestamp AT TIME ZONE 'America/New_York');
            ELSIF outcome = 'revoked' THEN
                b := gen_random_uuid();
                -- Revoked before, then given time and revoked again: the first notice goes, not orphaned.
                DELETE FROM public.messages m WHERE m.student_id = r.id AND m.batch = r.revoke_batch;
                UPDATE public.students SET state = 'unfollowed' WHERE id = r.id AND state = r.state;
                UPDATE public.follow_status SET revoked_at = now(), revoke_batch = b WHERE follow_status.student_id = r.id;
                INSERT INTO public.messages (student_id, batch, body) VALUES (r.id, b, p_revoke);
            ELSE
                IF outcome = 'restored' THEN
                    PERFORM set_config('studybuddy.follow_reopen', 'on', true);
                    UPDATE public.students SET state = 'active' WHERE id = r.id AND state = 'unfollowed';
                    INSERT INTO public.messages (student_id, batch, body) VALUES (r.id, gen_random_uuid(), p_restore);
                END IF;
                DELETE FROM public.messages m WHERE m.student_id = r.id AND m.batch IN (r.warn_batch, r.revoke_batch);
                DELETE FROM public.follow_status WHERE follow_status.student_id = r.id;
            END IF;
        END IF;
        RETURN NEXT;
    END LOOP;
    IF p_dry THEN
        UPDATE public.follower_imports SET preview = seen WHERE id = p_import;
    ELSE
        UPDATE public.follower_imports SET handles = '{{}}' WHERE applied_at IS NOT NULL;
        UPDATE public.follower_imports SET applied_at = now() WHERE id = p_import;
    END IF;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- Turning the gate off (review, 2026-10-03): every revoked account is active again, and every
-- warning and revocation message is taken down. Returns how many accounts were restored.
CREATE FUNCTION follow_release() RETURNS integer AS $$
DECLARE
    n integer;
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('studybuddy.follow_gate'));
    PERFORM set_config('studybuddy.follow_reopen', 'on', true);
    DELETE FROM public.messages m USING public.follow_status f
     WHERE m.student_id = f.student_id AND m.batch IN (f.warn_batch, f.revoke_batch);
    UPDATE public.students SET state = 'active' WHERE state = 'unfollowed';
    GET DIAGNOSTICS n = ROW_COUNT;
    DELETE FROM public.follow_status;
    RETURN n;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION follower_last_count(), follower_import(text[], text),
              follow_apply(uuid, date, text[], boolean, text, text, text), follow_release() FROM public;
GRANT EXECUTE ON FUNCTION follower_last_count(), follower_import(text[], text),
              follow_apply(uuid, date, text[], boolean, text, text, text), follow_release() TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


DOWN = (
    "SELECT follow_release(); "         # the gate's messages go with it, and no account stays revoked
    "DROP FUNCTION follower_last_count(), follower_import(text[], text), "
    "follow_apply(uuid, date, text[], boolean, text, text, text), follow_release(); "
    "DROP TRIGGER follow_keep_closed ON students; DROP FUNCTION follow_keep_closed(); "
    "DROP TABLE follow_status, follower_imports; ALTER TABLE preferences DROP COLUMN instagram; "
    "ALTER TABLE students DROP CONSTRAINT students_state_check; "
    "ALTER TABLE students ADD CONSTRAINT students_state_check "
    "CHECK (state IN ('waitlist', 'active', 'expired', 'deleted')); "
    "DELETE FROM admin_actions WHERE action = 'followers'; "
    "ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check; "
    "ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ("
    "'comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast', 'approve', 'path_on', 'path_off'))")


def downgrade() -> None:
    op.execute(DOWN)
