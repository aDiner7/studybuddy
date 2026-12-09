"""Review flags on a course extract (hosted-behavior §3 step 4): what a
person must look at before the extract is trusted. Stored beside the
payload so the Classes tab can show them.

Revision ID: 0004
Revises: 0003
"""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("ALTER TABLE course_extracts ADD COLUMN flags jsonb NOT NULL DEFAULT '[]'::jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE course_extracts DROP COLUMN flags")
