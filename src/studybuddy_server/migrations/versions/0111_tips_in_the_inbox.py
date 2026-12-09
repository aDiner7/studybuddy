"""The Tips page's three tips in the Inbox (Ari, 2026-10-12).

`claim_member_no`, the door the agent's first call goes through, sends the
three tips with the welcome, once, each a From StudyBuddy message linking `/tips`
(the dashboard draws it as the Tips tab). A new member's tips sit a second
apart under the welcome, so the Inbox shows the page's order.

Everyone already numbered gets them here, in one statement, so a student gets
all three or none. The backfill waits on no student a live transaction holds
(review of PR 221: a run's claim holds its row FOR UPDATE): it passes them by,
and `claim_member_no`, which every report_run calls, tops up a member who has
never had a tip. That also covers a first call made while this migrates, under
the old function. Messages are never deleted, so a tip marked Done is not sent
again. Existing members' tips are newer than their welcome, so they sit above it.

Revision ID: 0111
Revises: 0110
"""
from alembic import op

revision = "0111"
down_revision = "0110"

WELCOME = ("You''re member #' || mine || '. StudyBuddy is human-first, enabled by AI: the hours school took, "
           "given back for what matters to you. We''re building this with the members. Follow along on "
           "Instagram and TikTok. Your card is in Settings, under Account.")

TIPS = (
    "Tip: turn a lecture into notes. Record the class on your iPhone and send its transcript with the "
    "Send to StudyBuddy shortcut, or paste the transcript into your Claude or ChatGPT chat; your agent writes "
    "the notes and a quiz on its next run.",
    "Tip: have your agent work every night. Copy the ask on the Tips page into a new chat, and a scheduled "
    "task runs your agent each night, after StudyBuddy has fetched the day from Canvas, so the work is ready by morning.",
    "Tip: save a shortcut to StudyBuddy. Bookmark the link on the Tips page, or add it to your iPhone's Home "
    "Screen, and it always opens your StudyBuddy page.",
)


ROWS = ", ".join(f"({i}, '{t.replace(chr(39), chr(39) * 2)}')" for i, t in enumerate(TIPS, 1))
SEND = ("INSERT INTO public.messages (student_id, batch, body, link, sent_at) "
        "SELECT me, gen_random_uuid(), t.body, '/tips', now() - t.i * interval '1 second' "
        f"FROM (VALUES {ROWS}) t(i, body);")


def _claim(tips: bool) -> str:
    return f"""
CREATE OR REPLACE FUNCTION claim_member_no() RETURNS integer AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        mine integer;
BEGIN
    IF me IS NULL THEN
        RETURN NULL;
    END IF;
    SELECT member_no INTO mine FROM public.students WHERE id = me FOR UPDATE;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    IF mine IS NOT NULL THEN
        {"IF NOT EXISTS (SELECT 1 FROM public.messages WHERE student_id = me AND link = '/tips') THEN " + SEND + " END IF;" if tips else ""}
        RETURN mine;
    END IF;
    UPDATE public.member_counter SET n = n + 1 RETURNING n INTO mine;
    UPDATE public.students SET member_no = mine WHERE id = me;
    INSERT INTO public.messages (student_id, batch, body, link) VALUES (me, gen_random_uuid(),
        '{WELCOME}', '/member/card');
    {SEND if tips else ""}
    RETURN mine;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute(_claim(True))
    # Everyone numbered, alive and without a tip, whose row no live transaction holds: one batch a tip,
    # like `messages send --to all`. FOR KEY SHARE is the lock the messages foreign key takes anyway.
    op.execute(f"""
WITH s AS (SELECT id FROM students WHERE member_no IS NOT NULL AND state <> 'deleted'
           AND NOT EXISTS (SELECT 1 FROM messages m WHERE m.student_id = students.id AND m.link = '/tips')
           FOR KEY SHARE SKIP LOCKED),
     t AS (SELECT i, body, gen_random_uuid() AS batch FROM (VALUES {ROWS}) v(i, body))
INSERT INTO messages (student_id, batch, body, link, sent_at)
SELECT s.id, t.batch, t.body, '/tips', now() - t.i * interval '1 second' FROM s CROSS JOIN t""")


def downgrade() -> None:
    op.execute(_claim(False))
    op.execute("DELETE FROM messages WHERE link = '/tips'")
