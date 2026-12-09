"""The paraphraser's machine says it is alive (train 12 review): one row, written once a minute, read by
/admin/health.json. No web check reaches that machine, so its stopping showed only in Sentry.

Revision ID: 0155
Revises: 0154
"""
from alembic import op

revision = "0155"
down_revision = "0154"

UP = """
CREATE TABLE paraphraser_beat (
    one boolean PRIMARY KEY DEFAULT true CHECK (one),
    at  timestamptz NOT NULL
);
GRANT SELECT ON paraphraser_beat TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE paraphraser_beat")
