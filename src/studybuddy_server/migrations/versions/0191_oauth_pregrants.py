"""Open Muse is the Connect press (decision 2026-11-27): pressing a chat's button on StudyBuddy's page leaves one pregrant,
for that student and that chat, two minutes, used once. The next signed-in /oauth/authorize spends it, and issues a
code with no page only when the request is that chat's. A new press replaces the student's last (the student is the key),
so the table needs no sweep; revoking every connector deletes it.

Revision ID: 0191
Revises: 0190
"""
from alembic import op

revision = "0191"
down_revision = "0190"

UP = """
CREATE TABLE oauth_pregrants (
    student_id uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,   -- one press a student (Codex pass 1)
    chat       text NOT NULL CHECK (chat IN ('muse', 'claude', 'chatgpt')),
    generation integer NOT NULL,          -- students.auth_generation at the press: a revocation since voids it
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    used_at    timestamptz
);
SELECT private_table('oauth_pregrants');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE oauth_pregrants")
