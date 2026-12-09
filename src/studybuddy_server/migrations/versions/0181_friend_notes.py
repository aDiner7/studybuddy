"""A friend's note to whoever invited them (Ari, 2026-11-17): a `friend_news` row of its own (did 'note') carrying the
number of one of StudyBuddy's own funny lines (welcome.NOTES), never text anyone typed: two review passes found free text
kept getting past every cleaning rule, so Ari chose preset notes only. Written once per friend, ever
(`friend_noted` remembers it after the news is taken), through `note_to_referrer(note_id)`. The inviter's Muse reads
the line with the news `take_friends_news()` hands over. StudyBuddy sends nothing.

Revision ID: 0181
Revises: 0180
"""
from alembic import op

revision = "0181"
down_revision = "0180"

UP = """
ALTER TABLE friend_news DROP CONSTRAINT friend_news_did_check;
ALTER TABLE friend_news ADD CONSTRAINT friend_news_did_check CHECK (did IN ('joined', 'started', 'note'));
-- Exactly welcome.NOTES's numbers (Codex pass 3; a test holds them equal). A new note needs a migration that widens it.
ALTER TABLE friend_news ADD COLUMN note_id smallint CHECK (note_id BETWEEN 0 AND 3);

-- One note per friend, ever: the news row is deleted when taken, so the mark lives here (Codex pass 2).
CREATE TABLE friend_noted (
    friend  uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    at      timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON friend_noted FROM PUBLIC, studybuddy_app;

CREATE FUNCTION note_to_referrer(p_note_id integer) RETURNS boolean AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid; ref uuid;
BEGIN
    IF me IS NULL OR p_note_id IS NULL OR p_note_id NOT BETWEEN 0 AND 3 THEN RETURN false; END IF;
    SELECT s.referred_by INTO ref FROM public.students s JOIN public.students r ON r.id = s.referred_by AND NOT r.creator
     WHERE s.id = me AND s.state <> 'deleted';
    IF ref IS NULL THEN RETURN false; END IF;
    INSERT INTO public.friend_noted (friend) VALUES (me) ON CONFLICT DO NOTHING;
    IF NOT FOUND THEN RETURN false; END IF;
    INSERT INTO public.friend_news (referrer, friend, did, who, note_id)
    SELECT ref, me, 'note', public.masked_email(email), p_note_id FROM public.students WHERE id = me
    ON CONFLICT DO NOTHING;
    RETURN FOUND;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION note_to_referrer(integer) FROM public;
GRANT EXECUTE ON FUNCTION note_to_referrer(integer) TO studybuddy_app;

-- Whether a note sent to this link's owner would be delivered (Codex pass 4): the same rule note_to_referrer keeps, so
-- the welcome page offers the picker only where a note can arrive.
CREATE FUNCTION referrer_takes_notes(p_code text) RETURNS boolean AS $$
    SELECT EXISTS (SELECT 1 FROM public.students WHERE referral_code = p_code AND state <> 'deleted' AND NOT creator)
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION referrer_takes_notes(text) FROM public;
GRANT EXECUTE ON FUNCTION referrer_takes_notes(text) TO studybuddy_app;

CREATE OR REPLACE FUNCTION take_friends_news() RETURNS jsonb AS $$
    WITH taken AS (DELETE FROM public.friend_news
                    WHERE referrer = nullif(current_setting('studybuddy.student_id', true), '')::uuid
                    RETURNING who, did, at, note_id)
    SELECT public.friends_news() || jsonb_build_object('news',
           coalesce((SELECT jsonb_agg(jsonb_strip_nulls(jsonb_build_object('who', who, 'did', did, 'note_id', note_id))
                                      ORDER BY at, did, who) FROM taken),
                    '[]'::jsonb))
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
"""

DOWN = """
CREATE OR REPLACE FUNCTION take_friends_news() RETURNS jsonb AS $$
    WITH taken AS (DELETE FROM public.friend_news
                    WHERE referrer = nullif(current_setting('studybuddy.student_id', true), '')::uuid
                    RETURNING who, did, at)
    SELECT public.friends_news() || jsonb_build_object('news',
           coalesce((SELECT jsonb_agg(jsonb_build_object('who', who, 'did', did) ORDER BY at, did, who) FROM taken),
                    '[]'::jsonb))
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
DROP FUNCTION referrer_takes_notes(text);
DROP FUNCTION note_to_referrer(integer);
DROP TABLE friend_noted;
DELETE FROM friend_news WHERE did = 'note';
ALTER TABLE friend_news DROP COLUMN note_id;
ALTER TABLE friend_news DROP CONSTRAINT friend_news_did_check;
ALTER TABLE friend_news ADD CONSTRAINT friend_news_did_check CHECK (did IN ('joined', 'started'));
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute(DOWN)
