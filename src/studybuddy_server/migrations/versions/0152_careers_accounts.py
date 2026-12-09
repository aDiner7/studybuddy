"""Which of Gmail, Happenstance, Apollo and Cosign the student's Careers agent can use (Ari, 2026-10-26: a page in
Careers to connect them and see which are connected). StudyBuddy cannot see a chat app's connections, so each run the agent
says (careers_accounts), as the school agent says its Google apps (0102), and Careers' Connectors tab shows it.
`careers_accounts_app` is the app that said (claude or chatgpt). NULL until the agent first says.

Revision ID: 0152
Revises: 0151
"""
from alembic import op

revision = "0152"
down_revision = "0151"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN careers_accounts text[], ADD COLUMN careers_accounts_at timestamptz, "
               "ADD COLUMN careers_accounts_app text")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN careers_accounts, DROP COLUMN careers_accounts_at, "
               "DROP COLUMN careers_accounts_app")
