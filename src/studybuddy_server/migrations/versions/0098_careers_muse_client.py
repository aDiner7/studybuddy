"""Muse's fixed client comes back, for StudyBuddy Careers only (decision
2026-10-08, StudyBuddy Careers is its own connector; spec T0).

The row is 0044's, word for word. What keeps it out of school is the
`/mcp` route, which refuses a `studybuddy-muse` bearer: Muse is retired for
school (2026-10-03) and that stands.

Revision ID: 0098
Revises: 0097
"""
from alembic import op

revision = "0098"
down_revision = "0097"


def upgrade() -> None:
    op.execute("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) "
               "VALUES ('studybuddy-muse', 'Muse', '[\"https://agent.meta.ai/api/hatch/oauth/callback\"]'::jsonb) "
               "ON CONFLICT (client_id) DO NOTHING")


def downgrade() -> None:
    # Its codes and tokens reference it, so they go first (as 0044's downgrade).
    op.execute("DELETE FROM oauth_codes WHERE client_id = 'studybuddy-muse'; "
               "DELETE FROM connector_tokens WHERE client_id = 'studybuddy-muse'; "
               "DELETE FROM oauth_clients WHERE client_id = 'studybuddy-muse'")
