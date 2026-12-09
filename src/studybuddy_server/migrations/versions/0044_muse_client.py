"""Muse gets a fixed OAuth client, `studybuddy-muse`.

Muse's connector form asks for a Client ID instead of registering itself
(Alejandro, 2026-09-23), so a student had nothing to type there. The client
is public (no secret, PKCE) and bound to Muse's own callback, so the ID is
not a credential and can be printed in the prompt and on the setup page.

Revision ID: 0044
Revises: 0043
"""
from alembic import op

revision = "0044"
down_revision = "0043"

SQL = """
INSERT INTO oauth_clients (client_id, client_name, redirect_uris)
VALUES ('studybuddy-muse', 'Muse', '["https://agent.meta.ai/api/hatch/oauth/callback"]'::jsonb)
ON CONFLICT (client_id) DO NOTHING;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    # Its codes and tokens reference it, so they go first: those grants end with it.
    op.execute("DELETE FROM oauth_codes WHERE client_id = 'studybuddy-muse'; "
               "DELETE FROM connector_tokens WHERE client_id = 'studybuddy-muse'; "
               "DELETE FROM oauth_clients WHERE client_id = 'studybuddy-muse'")
