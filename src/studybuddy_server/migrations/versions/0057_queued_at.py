"""When an item went back to the queue (2026-09-30).

`restage_notes` flips a done chapter to queued and the row keeps the day it
was first staged. The "connected and wrote nothing" checks ask whether the
agent called since work was waiting, by `created_at`: sixty-five chapters
restaged in the evening made a 02:00 look at an empty queue read as a run
that ignored them. A restage stamps `queued_at`; the checks read it before
`created_at`. Null on every item that was only ever staged once.

The chapters restaged before this and still unwritten are stamped now: later
than any call already made, so the false notice goes, and earlier than the
next run, so one that writes nothing still counts. Only a restage writes
that rule.

Revision ID: 0057
Revises: 0056
"""
from alembic import op

revision = "0057"
down_revision = "0056"


def upgrade() -> None:
    op.execute("ALTER TABLE work_items ADD COLUMN queued_at timestamptz")
    op.execute("UPDATE work_items SET queued_at = now() WHERE status IN ('queued', 'claimed') "
               "AND brief->>'rule' LIKE '%Rewrite: this chapter was written before the format below existed%'")


def downgrade() -> None:
    op.execute("ALTER TABLE work_items DROP COLUMN queued_at")
