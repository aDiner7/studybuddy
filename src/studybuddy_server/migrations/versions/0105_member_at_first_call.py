"""Membership starts at the agent's first call (decision 2026-10-11).

`claim_member_no` is now called by whoami, not only by report_run. Anyone
whose agent has already called StudyBuddy and holds no number (their agent never
closed a run) is numbered here, in the order of their first call, and gets
the welcome the door would have sent; one whose row is busy at release is
left to their own next whoami. The door itself is unchanged.

Revision ID: 0105
Revises: 0104
"""
from alembic import op

revision = "0105"
down_revision = "0104"

WELCOME = ("You''re member #' || mine || '. StudyBuddy is human-first, enabled by AI: the hours school took, "
           "given back for what matters to you. We''re building this with the members. Follow along on "
           "Instagram and TikTok. Your card is in Settings, under Account.")

BACKFILL = f"""
DO $$
DECLARE r record;
        mine integer;
        locked uuid[];
BEGIN
    -- The backfill never waits on a student row: it takes FOR UPDATE on every candidate no one else
    -- holds and skips the rest, so no live transaction can be in a cycle with it, whatever order that
    -- transaction takes its locks in (Codex passes 2-5 each found one more such order). A skipped
    -- student, or one whose first call lands after this lock, is numbered by their own next whoami.
    SELECT array_agg(id) INTO locked FROM (SELECT id FROM students WHERE member_no IS NULL
        AND id IN (SELECT student_id FROM agent_calls) FOR UPDATE SKIP LOCKED) c;
    FOR r IN SELECT s.id FROM students s JOIN agent_calls a ON a.student_id = s.id
             WHERE s.id = ANY(locked) GROUP BY s.id ORDER BY min(a.at), s.id LOOP
        UPDATE member_counter SET n = n + 1 RETURNING n INTO mine;
        UPDATE students SET member_no = mine WHERE id = r.id;
        INSERT INTO messages (student_id, batch, body, link)
            VALUES (r.id, gen_random_uuid(), '{WELCOME}', '/member/card');
    END LOOP;
END $$;
"""


def upgrade() -> None:
    op.execute(BACKFILL)


def downgrade() -> None:
    pass        # a number is permanent (decision 2026-10-03): nothing to take back
