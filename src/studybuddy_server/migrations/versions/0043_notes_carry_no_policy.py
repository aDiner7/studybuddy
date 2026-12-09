"""Notes and mock papers already staged lose their course AI policy.

The brief for a notes item and a mock paper stopped carrying the course's
AI policy on 2026-09-17: nothing in either is ever handed in, so quoting a
submission rule at the agent and then arguing past it invented a conflict
that was not there, and one student's agent declined ten notes items over
it. New items are staged without it; this strips it from the ones already
waiting, which keep their brief until their material changes, and adds the
line that says what the item is. Homework briefs keep their quote.

Revision ID: 0043
Revises: 0042
"""
from alembic import op

revision = "0043"
down_revision = "0042"

PRIVATE_NOTE = ("Revision material for this student alone, written from their own course files. "
                "It is never submitted, by StudyBuddy or by anyone, and no part of it is handed in.")

SQL = f"""
UPDATE work_items
   SET brief = (brief - 'policy') || jsonb_build_object('private', {PRIVATE_NOTE!r}::text)
 WHERE kind IN ('notes', 'mock_exam')
   AND status IN ('queued', 'claimed')
   AND brief ? 'policy';
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    # The quote it carried is the course's current one; a re-stage restores
    # the shape either way, so the key is simply dropped again.
    op.execute("UPDATE work_items SET brief = brief - 'private' "
               "WHERE kind IN ('notes', 'mock_exam') AND brief ? 'private'")
