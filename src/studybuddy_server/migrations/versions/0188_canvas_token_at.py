"""When the Canvas token was stored (2026-11-22): a refused token is told to the student only for a run that finished
after the token it used was stored. student_secrets.updated_at also moves with Google's credentials, so it cannot say
that (Codex gate pass 1). Set where the Canvas token is written: a paste and a renewal. Left unknown for tokens
already stored: updated_at may be Google's time, and an unknown time lets a refusal on file count (Codex gate pass 2).

Revision ID: 0188
Revises: 0187
"""
from alembic import op

revision = "0188"
down_revision = "0187"


def upgrade() -> None:
    op.execute("ALTER TABLE student_secrets ADD COLUMN canvas_token_at timestamptz")


def downgrade() -> None:
    op.execute("ALTER TABLE student_secrets DROP COLUMN canvas_token_at")
