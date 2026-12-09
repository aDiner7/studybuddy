"""The member welcome links the card (Ari, 2026-10-04).

`messages.link`: a StudyBuddy page a message opens, drawn under it as a link. Only
a path on StudyBuddy itself, so a message can never send a student off StudyBuddy.
`claim_member_no` sends the welcome with `/member/card`, and every welcome
already sent gets it too. The words stay as they were.

Revision ID: 0088
Revises: 0087
"""
from alembic import op

revision = "0088"
down_revision = "0087"

WELCOME = ("You''re member #' || mine || '. StudyBuddy is human-first, enabled by AI: the hours school took, "
           "given back for what matters to you. We''re building this with the members. Follow along on "
           "Instagram and TikTok. Your card is in Settings, under Account.")


def _claim(link: bool) -> str:
    send = ("INSERT INTO public.messages (student_id, batch, body, link) VALUES (me, gen_random_uuid(), "
            f"'{WELCOME}', '/member/card');" if link else
            f"INSERT INTO public.messages (student_id, batch, body) VALUES (me, gen_random_uuid(), '{WELCOME}');")
    return f"""
CREATE OR REPLACE FUNCTION claim_member_no() RETURNS integer AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        mine integer;
BEGIN
    IF me IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT member_no INTO mine FROM public.students WHERE id = me FOR UPDATE;
    IF NOT FOUND OR mine IS NOT NULL THEN
        RETURN mine;
    END IF;
    UPDATE public.member_counter SET n = n + 1 RETURNING n INTO mine;
    UPDATE public.students SET member_no = mine WHERE id = me;
    {send}
    RETURN mine;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute("ALTER TABLE messages ADD COLUMN link text CHECK (link ~ '^(/[a-z0-9_-]+)+$')")
    op.execute(_claim(True))
    op.execute("UPDATE messages SET link = '/member/card' WHERE body LIKE 'You''re member #%. StudyBuddy is human-first, enabled by AI:%'")


def downgrade() -> None:
    op.execute(_claim(False))
    op.execute("ALTER TABLE messages DROP COLUMN link")
