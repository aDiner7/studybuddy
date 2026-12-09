"""StudyBuddy Careers S2 (spec 2026-10-08): `preferences.careers_plan`, the
student's plan for their search, beside `careers_profile` (the search
itself, which the sorter reads). Season, industries, company stage,
companies to avoid, network, hours a week and messages a week. Kept apart
so that nothing in it reaches the sorter.

Revision ID: 0099
Revises: 0098
"""
from alembic import op

revision = "0099"
down_revision = "0098"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ADD COLUMN careers_plan jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE preferences DROP COLUMN careers_plan")
