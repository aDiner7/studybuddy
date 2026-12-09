"""The way back to the page in Claude (2026-10-03): the link of the artifact
the student's Claude last published, which /open sends them to. A claude.ai
artifact link only; tools.artifact_link checks it before it is kept.
`artifact_url_confirmed` is the one the student opened from /open's question
(Codex, 2026-10-03): a new link is shown once before the bookmark goes there.

Revision ID: 0079
Revises: 0078
"""
from alembic import op

revision = "0079"
down_revision = "0078"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN artifact_url text, ADD COLUMN artifact_url_confirmed text")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN artifact_url, DROP COLUMN artifact_url_confirmed")
