"""Homework the agent parked over the course's AI policy is offered again (decision 2026-10-13, StudyBuddy no longer
reads the AI policy). Before then a homework brief quoted the course's rule, and an agent that read a ban named the
item in report_run's skipped: parked as `needs_you` for good, shown as waiting on the student, never offered again.
StudyBuddy quotes no policy now, so an item parked for that reason, with nothing written for it, goes back to the queue
without its old quote, stamped as queued now so the "wrote nothing" checks read it as new (0057). The reason must
name AI as well as a policy word: "Late submissions not permitted" stays parked.

Revision ID: 0116
Revises: 0115
"""
from alembic import op

revision = "0116"
down_revision = "0115"

# alert.POLICY_WORDS, as they stood on 2026-10-13.
POLICY_WORDS = ("prohibit", "ai policy", "generative", "academic integrity", "not permitted", "forbid")

UP = """
UPDATE work_items w
   SET status = 'queued', needs_you = NULL, claimed_until = NULL, queued_at = now(), brief = brief - 'policy'
 WHERE w.kind = 'homework'
   AND w.status = 'needs_you'
   AND NOT EXISTS (SELECT 1 FROM submissions x WHERE x.item_id = w.id)
   AND w.needs_you ~* '\\m(ai|chatgpt|generative|artificial intelligence)\\M|\\ma\\.i\\.'
   AND (""" + " OR ".join(f"lower(w.needs_you) LIKE '%{word}%'" for word in POLICY_WORDS) + ")"


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    # Which items were parked, and why, is not kept: an item the agent still will not write it parks again.
    pass
