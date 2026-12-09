"""Ari's own friend notes (2026-11-17) take new numbers, 4-7, so a note already picked with one of the first four keeps
its words (train 89 review). The bound in friend_news.note_id and note_to_referrer widens from 0-3 to 0-7.

Revision ID: 0182
Revises: 0181
"""
from alembic import op

revision = "0182"
down_revision = "0181"


def _bound(top: int) -> str:
    return f"""
ALTER TABLE friend_news DROP CONSTRAINT friend_news_note_id_check;
ALTER TABLE friend_news ADD CONSTRAINT friend_news_note_id_check CHECK (note_id BETWEEN 0 AND {top});
CREATE OR REPLACE FUNCTION note_to_referrer(p_note_id integer) RETURNS boolean AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid; ref uuid;
BEGIN
    IF me IS NULL OR p_note_id IS NULL OR p_note_id NOT BETWEEN 0 AND {top} THEN RETURN false; END IF;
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
"""


def upgrade() -> None:
    op.execute(_bound(7))


def downgrade() -> None:
    op.execute("DELETE FROM friend_news WHERE note_id > 3;" + _bound(3))
