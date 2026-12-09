"""The member welcome is a message in the Inbox, not a box on Today (Ari, 2026-10-03).

`claim_member_no` sends it in the same transaction that numbers the student,
so a rolled-back run sends nothing. The app role may not write a message
(0053), and here it does not: the door does, as its owner. A member numbered
before this and never welcomed gets the message now. `member_welcomed` (0083)
is no longer read; Done on the message is the dismissal.

Revision ID: 0084
Revises: 0083
"""
from alembic import op

revision = "0084"
down_revision = "0083"

WELCOME = ("You''re member #' || {n} || '. StudyBuddy is human-first, enabled by AI: the hours school took, "
           "given back for what matters to you. We''re building this with the members. Follow along on "
           "Instagram and TikTok. Your card is in Settings, under Account.")


def _claim(welcome: bool) -> str:
    send = (f"INSERT INTO public.messages (student_id, batch, body) VALUES (me, gen_random_uuid(), "
            f"'{WELCOME.format(n='mine')}');" if welcome else "")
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
    op.execute(_claim(True))
    op.execute("INSERT INTO messages (student_id, batch, body) "
               f"SELECT s.id, gen_random_uuid(), '{WELCOME.format(n='s.member_no')}' FROM students s "
               "LEFT JOIN preferences p ON p.student_id = s.id "
               "WHERE s.member_no IS NOT NULL AND NOT coalesce(p.member_welcomed, false)")


def downgrade() -> None:
    op.execute(_claim(False))
