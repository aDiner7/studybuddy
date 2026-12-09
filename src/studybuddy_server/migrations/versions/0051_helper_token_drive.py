"""A helper token says whether it may borrow Drive (Ari, 2026-09-29): the
token Settings makes for the Send to StudyBuddy shortcut only sends lectures in,
and only a laptop helper token may ask GET /helper/drive for an hour of
read access. Tokens issued before this keep it, so a running helper goes on.

Revision ID: 0051
Revises: 0050
"""
from alembic import op

revision = "0051"
down_revision = "0050"


def upgrade() -> None:
    op.execute("ALTER TABLE helper_tokens ADD COLUMN drive boolean NOT NULL DEFAULT false; "
               "UPDATE helper_tokens SET drive = true")


def downgrade() -> None:
    op.execute("ALTER TABLE helper_tokens DROP COLUMN drive")
