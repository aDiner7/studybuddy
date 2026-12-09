"""The student's agent tells them when a friend joins or starts using StudyBuddy (Ari, 2026-11-16).

`friend_news` holds one row per event not yet told: a friend's referral set (a trigger on `students.referred_by`)
and a friend counted (a trigger on `referral_activations`), each naming the friend by a masked address as the Inbox
names them. `friends_news()`, in the student's own scope, is what whoami reads in its one statement: how many friends
joined through the link, how many counted toward the three (deleted ones too), whether StudyBuddy is free for good, and
whether news waits. `take_friends_news()` deletes the student's rows and returns them, so each is told once whatever
the timing (Codex pass 5: a cursor on creation times lost a referral set late and could tell one twice). A
creator's link earns cash, not friends, so a creator's friends make no news. Existing accounts start from the
deploy: nothing that happened before it is news.

Revision ID: 0178
Revises: 0177
"""
from alembic import op

revision = "0178"
down_revision = "0177"

UP = r"""
CREATE TABLE friend_news (
    referrer  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    friend    uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    did       text NOT NULL CHECK (did IN ('joined', 'started')),
    who       text NOT NULL,
    at        timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (referrer, friend, did)
);
CREATE INDEX friend_news_by_friend ON friend_news (friend);
REVOKE ALL ON friend_news FROM PUBLIC, studybuddy_app;     -- read and taken only through the doors below

CREATE FUNCTION masked_email(e text) RETURNS text AS $$
    SELECT left(e, 1) || '•••@' || split_part(e, '@', 2)
$$ LANGUAGE sql IMMUTABLE SET search_path = public, pg_temp;

-- No row lock on the referrer (Codex pass 8: one taken here, inside a trigger, crossed the referral path's locks and
-- could deadlock a re-link against a count). A creator flag set in the same instant can leave one row behind.
CREATE FUNCTION note_friend_news(p_referrer uuid, p_friend uuid, p_did text) RETURNS void AS $$
    INSERT INTO public.friend_news (referrer, friend, did, who)
    SELECT p_referrer, f.id, p_did, public.masked_email(f.email)
      FROM public.students f JOIN public.students r ON r.id = p_referrer AND NOT r.creator
     WHERE f.id = p_friend
    ON CONFLICT DO NOTHING
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION note_friend_news(uuid, uuid, text) FROM public;

CREATE FUNCTION friend_joined() RETURNS trigger AS $$
BEGIN
    IF NEW.referred_by IS NOT NULL AND (TG_OP = 'INSERT' OR NEW.referred_by IS DISTINCT FROM OLD.referred_by) THEN
        PERFORM public.note_friend_news(NEW.referred_by, NEW.id, 'joined');
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE TRIGGER friend_joined AFTER INSERT OR UPDATE OF referred_by ON students
    FOR EACH ROW EXECUTE FUNCTION friend_joined();

CREATE FUNCTION friend_started() RETURNS trigger AS $$
BEGIN
    IF NEW.referrer IS NOT NULL AND NEW.friend IS NOT NULL THEN
        PERFORM public.note_friend_news(NEW.referrer, NEW.friend, 'started');
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE TRIGGER friend_started AFTER INSERT ON referral_activations
    FOR EACH ROW EXECUTE FUNCTION friend_started();

-- A referrer who becomes a creator is told no more news, so what waits is cleared with it (Codex pass 6).
CREATE FUNCTION creator_news_cleared() RETURNS trigger AS $$
BEGIN
    IF NEW.creator AND NOT OLD.creator THEN
        DELETE FROM public.friend_news WHERE referrer = NEW.id;
    END IF;
    RETURN NULL;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE TRIGGER creator_news_cleared AFTER UPDATE OF creator ON students
    FOR EACH ROW EXECUTE FUNCTION creator_news_cleared();

CREATE FUNCTION friends_news() RETURNS jsonb AS $$
    WITH me AS (SELECT id, unlocked_at IS NOT NULL OR founding AS free, creator FROM public.students
                 WHERE id = nullif(current_setting('studybuddy.student_id', true), '')::uuid)
    SELECT CASE WHEN me.creator THEN NULL ELSE jsonb_build_object(
        'joined', (SELECT count(*) FROM public.students s WHERE s.referred_by = me.id AND s.state <> 'deleted'),
        'started', (SELECT count(*) FROM public.referral_activations WHERE referrer = me.id),
        'free', me.free,
        'waiting', EXISTS (SELECT 1 FROM public.friend_news WHERE referrer = me.id)) END
      FROM me
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION friends_news() FROM public;
GRANT EXECUTE ON FUNCTION friends_news() TO studybuddy_app;

-- The student's news, taken: deleted as it is returned, so two whoami at once cannot both have the same piece. The
-- counts come from the same statement, so news is never told beside counts read before it (Codex pass 9).
CREATE FUNCTION take_friends_news() RETURNS jsonb AS $$
    WITH taken AS (DELETE FROM public.friend_news
                    WHERE referrer = nullif(current_setting('studybuddy.student_id', true), '')::uuid
                    RETURNING who, did, at)
    SELECT public.friends_news() || jsonb_build_object('news',
           coalesce((SELECT jsonb_agg(jsonb_build_object('who', who, 'did', did) ORDER BY at, did, who) FROM taken),
                    '[]'::jsonb))
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION take_friends_news() FROM public;
GRANT EXECUTE ON FUNCTION take_friends_news() TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION take_friends_news(); DROP FUNCTION friends_news(); "
               "DROP TRIGGER friend_started ON referral_activations; DROP FUNCTION friend_started(); "
               "DROP TRIGGER friend_joined ON students; DROP FUNCTION friend_joined(); "
               "DROP TRIGGER creator_news_cleared ON students; DROP FUNCTION creator_news_cleared(); "
               "DROP FUNCTION note_friend_news(uuid, uuid, text); DROP FUNCTION masked_email(text); "
               "DROP TABLE friend_news")
