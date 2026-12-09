"""Which of Gmail, Google Calendar and Google Drive the student's agent can use (Ari, 2026-10-10: a friend's
ChatGPT had none and nothing said so). StudyBuddy cannot see a chat app's connections, so each run the agent
says, and Today names what is missing. `chat_apps_app` is the app that said (claude or chatgpt): a report
counts only for it (Codex, 2026-10-10). NULL until the agent first says.

Revision ID: 0102
Revises: 0101
"""
from alembic import op

revision = "0102"
down_revision = "0101"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN chat_apps text[], ADD COLUMN chat_apps_at timestamptz, "
               "ADD COLUMN chat_apps_app text")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN chat_apps, DROP COLUMN chat_apps_at, DROP COLUMN chat_apps_app")
