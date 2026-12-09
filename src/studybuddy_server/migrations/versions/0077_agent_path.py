"""The agent path is an opt-in test (decision 2026-10-02): a student on it
has their own agent sort their job leads and read their syllabi, and the
server's own models skip them. Everyone else is served as before.

`preferences.agent_path`: off unless an admin turns it on, from the
account's page; the action log takes `path_on` and `path_off`.

Revision ID: 0077
Revises: 0076
"""
from alembic import op

revision = "0077"
down_revision = "0076"


ACTIONS = "'comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast', 'approve'"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN agent_path boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check")
    op.execute(f"ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check "
               f"CHECK (action IN ({ACTIONS}, 'path_on', 'path_off'))")


def downgrade() -> None:
    op.execute("DELETE FROM admin_actions WHERE action IN ('path_on', 'path_off')")
    op.execute("ALTER TABLE admin_actions DROP CONSTRAINT admin_actions_action_check")
    op.execute(f"ALTER TABLE admin_actions ADD CONSTRAINT admin_actions_action_check CHECK (action IN ({ACTIONS}))")
    op.execute("ALTER TABLE preferences DROP COLUMN agent_path")
