"""Connect Canvas in one click (decision 2026-10-04): each bookmark code carries
a random nonce, used up by a row here in the same transaction that stores the
token, so a code links once whatever the clocks say (Codex, 2026-10-04: the
first cut leaned on student_secrets.updated_at). Private like every table that
names a student, so an account's deletion takes it.

Revision ID: 0089
Revises: 0088
"""
from alembic import op

revision = "0089"
down_revision = "0088"

UP = """
CREATE TABLE canvas_click_used (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    nonce      text NOT NULL,
    used_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, nonce)
);
SELECT private_table('canvas_click_used');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE canvas_click_used")
