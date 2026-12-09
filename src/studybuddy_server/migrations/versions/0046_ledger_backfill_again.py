"""The used-sessions ledger is backfilled a second time, after 0045 is in place.

Codex's third pass (2026-09-25): 0045 read `payments` into
consumed_sessions before it replaced record_payment, and the app keeps
serving during a deploy, so a payment the old function committed in that
window has no ledger row and could be replayed after an account deletion.
Every payment written since goes through the new function, so reading
`payments` again now leaves nothing behind. Idempotent.

Revision ID: 0046
Revises: 0045
"""
from alembic import op

revision = "0046"
down_revision = "0045"

SQL = """
INSERT INTO consumed_sessions (session_id) SELECT session_id FROM payments ON CONFLICT DO NOTHING;
INSERT INTO consumed_sessions (session_id) SELECT session_id FROM held_payments
    WHERE claimed_by IS NOT NULL OR claimed_at IS NOT NULL ON CONFLICT DO NOTHING;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    # Rows it added are indistinguishable from 0045's, and removing a used session would reopen it.
    pass
