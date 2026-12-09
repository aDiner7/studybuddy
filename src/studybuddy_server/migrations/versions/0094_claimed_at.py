"""When an item was claimed (Codex, 2026-10-05).

`work_items.claimed_at`: ChatGPT's claims last an hour and Claude's six, so the time an
item was taken can no longer be worked out from `claimed_until` less one length. A
claim taken before this column existed is a six-hour one.

`work_items.cut_readings`: the readings cut from the brief the last get_item handed out
(ChatGPT's), so the student is told on the work written from it whoever submits it (Codex).

Revision ID: 0094
Revises: 0093
"""
from alembic import op

revision = "0094"
down_revision = "0093"


def upgrade() -> None:
    op.execute("ALTER TABLE work_items ADD COLUMN claimed_at timestamptz, ADD COLUMN cut_readings text[]")


def downgrade() -> None:
    op.execute("ALTER TABLE work_items DROP COLUMN claimed_at, DROP COLUMN cut_readings")
