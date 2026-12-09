"""A chapter can be shared with the class (decision 2026-10-06).

`shared_notes`: one link to one notes submission, by an unguessable token.
The app role reads its own rows and writes none: a link is turned off
through `turn_off_shared_notes`, and never comes back on;
a link is made through `share_notes`, which takes only the student's own
notes, never a draft or a mock exam, so a page that offered the button by
mistake still shares nothing else. A classmate who opens the link has no
student scope: `open_shared_notes` is their one door, and it counts the view.
`count_share_signup` counts a sign-up the link brought in, and `share_totals`
gives the admin page its line.

Revision ID: 0095
Revises: 0094
"""
from alembic import op

revision = "0095"
down_revision = "0094"

SQL = """
CREATE TABLE shared_notes (
    id            uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    submission_id uuid NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    token         text NOT NULL UNIQUE CHECK (char_length(token) >= 20),
    anonymous     boolean NOT NULL DEFAULT false,
    views         integer NOT NULL DEFAULT 0,
    signups       integer NOT NULL DEFAULT 0,
    created_at    timestamptz NOT NULL DEFAULT now(),
    revoked_at    timestamptz
);
CREATE UNIQUE INDEX shared_notes_one_live ON shared_notes (submission_id) WHERE revoked_at IS NULL;
SELECT private_table('shared_notes');
-- 0001's default privileges hand every new table to studybuddy_app: here it reads its own rows, nothing more.
-- Every write is a door, so a link turned off stays off (Codex, 2026-10-06: a column grant let
-- revoked_at go back to NULL).
REVOKE INSERT, UPDATE, DELETE ON shared_notes FROM studybuddy_app;

-- One row per student a link brought in: a sign-up counts once, however often the door is called.
CREATE TABLE share_signups (
    referred_student uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    share_id         uuid NOT NULL REFERENCES shared_notes(id) ON DELETE CASCADE,
    created_at       timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON share_signups FROM public, studybuddy_app;

-- A link's sign-ups are the referred accounts that still exist: a row in, one more; an account
-- deleted (the row cascades), one fewer. Deleting and joining again never adds up (Codex, 2026-10-06).
CREATE FUNCTION share_signups_count() RETURNS trigger AS $$
BEGIN
    UPDATE public.shared_notes SET signups = signups + CASE WHEN TG_OP = 'INSERT' THEN 1 ELSE -1 END
     WHERE id = CASE WHEN TG_OP = 'INSERT' THEN NEW.share_id ELSE OLD.share_id END;
    RETURN NULL;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION share_signups_count() FROM public;
CREATE TRIGGER share_signups_count AFTER INSERT OR DELETE ON share_signups
    FOR EACH ROW EXECUTE FUNCTION share_signups_count();

CREATE FUNCTION share_notes(p_submission uuid, p_anonymous boolean, p_token text) RETURNS text AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        live text;
BEGIN
    IF me IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.submissions s JOIN public.work_items w ON w.id = s.item_id
         WHERE s.id = p_submission AND s.student_id = me AND s.kind = 'notes' AND w.kind = 'notes') THEN
        RETURN NULL;
    END IF;
    INSERT INTO public.shared_notes (student_id, submission_id, token, anonymous)
    VALUES (me, p_submission, p_token, p_anonymous)
    ON CONFLICT (submission_id) WHERE revoked_at IS NULL DO NOTHING;
    SELECT token INTO live FROM public.shared_notes WHERE submission_id = p_submission AND revoked_at IS NULL;
    RETURN live;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION share_notes(uuid, boolean, text) FROM public;
GRANT EXECUTE ON FUNCTION share_notes(uuid, boolean, text) TO studybuddy_app;

CREATE FUNCTION open_shared_notes(p_token text)
RETURNS TABLE (title text, chapter text, content text, quiz jsonb, first_name text, referral_code text) AS $$
    UPDATE public.shared_notes n SET views = n.views + 1
      FROM public.submissions s
      JOIN public.work_items w ON w.id = s.item_id
      JOIN public.students st ON st.id = s.student_id
     WHERE n.token = p_token AND n.revoked_at IS NULL AND s.id = n.submission_id
       AND s.kind = 'notes' AND w.kind = 'notes' AND st.state <> 'deleted'
    RETURNING w.title, s.meta->>'chapter', s.content, coalesce(s.meta->'quiz', '[]'::jsonb),
              CASE WHEN n.anonymous THEN NULL ELSE nullif(split_part(btrim(st.name), ' ', 1), '') END,
              st.referral_code;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION open_shared_notes(text) FROM public;
GRANT EXECUTE ON FUNCTION open_shared_notes(text) TO studybuddy_app;

CREATE FUNCTION turn_off_shared_notes(p_submission uuid) RETURNS void AS $$
    UPDATE public.shared_notes SET revoked_at = now()
     WHERE submission_id = p_submission AND revoked_at IS NULL
       AND student_id = nullif(current_setting('studybuddy.student_id', true), '')::uuid;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION turn_off_shared_notes(uuid) FROM public;
GRANT EXECUTE ON FUNCTION turn_off_shared_notes(uuid) TO studybuddy_app;

-- A sign-up counts on a live link only when the student in scope was referred by that link's
-- owner (set_referrer, once), and only once a student (Codex, 2026-10-06: the count could be
-- called again, unscoped, or for a link whose owner did not refer them).
CREATE FUNCTION count_share_signup(p_token text) RETURNS void AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        link uuid;
BEGIN
    IF me IS NULL THEN RETURN; END IF;
    SELECT n.id INTO link FROM public.shared_notes n JOIN public.students st ON st.id = me
     WHERE n.token = p_token AND n.revoked_at IS NULL AND st.referred_by = n.student_id
       FOR UPDATE OF n;                 -- a link being turned off waits, or is waited for (Codex, 2026-10-06)
    IF link IS NULL THEN RETURN; END IF;
    -- The trigger on share_signups counts it.
    INSERT INTO public.share_signups (referred_student, share_id) VALUES (me, link) ON CONFLICT DO NOTHING;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION count_share_signup(text) FROM public;
GRANT EXECUTE ON FUNCTION count_share_signup(text) TO studybuddy_app;

-- The admin's line: links ever made, opens and sign-ups, as totals only.
CREATE FUNCTION share_totals(OUT links bigint, OUT views bigint, OUT signups bigint) AS $$
    SELECT count(*), coalesce(sum(views), 0), coalesce(sum(signups), 0) FROM public.shared_notes;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION share_totals() FROM public;
GRANT EXECUTE ON FUNCTION share_totals() TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION share_totals(); DROP FUNCTION count_share_signup(text); DROP FUNCTION turn_off_shared_notes(uuid); "
               "DROP TABLE share_signups; DROP FUNCTION share_signups_count(); DROP FUNCTION open_shared_notes(text); "
               "DROP FUNCTION share_notes(uuid, boolean, text); DROP TABLE shared_notes")
