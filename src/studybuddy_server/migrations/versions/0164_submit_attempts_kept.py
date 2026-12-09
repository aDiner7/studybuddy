"""A failed submit keeps its payload and its failure on the item
(harness slice "don't lose work, don't hide work", spec 2026-11-08
item 6: ~/workspace/studybuddy-manual-test/GOOD-BAD-UGLY.md).

Until now a submit's payload existed only in the request that carried
it. `_submit`'s store is one transaction, so a write that failed on
StudyBuddy's side rolled back cleanly — and took the agent's exact words
with it, leaving no record that an attempt had happened at all. The
Nov 4, 2026 night made it real: submit_notes met HTTP 502 twice (the
class of failure this codebase already knows — a submit outliving
the proxy, see the 2026-10-22 note in submit_draft), the POL-1301
notes item later left the queue, and the prepared text was nowhere,
so nothing could be retried until StudyBuddy re-staged the item.

`kept_submit` is the payload of the most recent submit attempt that
has not landed as a version — {kind, content, meta}, exactly what
`_submit` was handed — written in its own committed transaction
before the store is tried, so it survives the store's rollback, a
dead process and a lost answer alike. A landed submit clears it (the
submissions row is then the durable copy). `submit_error` and
`submit_failed_at` record a store that failed (the error's type name
only: an error's text can carry the student's words), and
`submit_attempts` counts the attempts an item has been handed.

Revision ID: 0164
Revises: 0163
"""
from alembic import op

revision = "0164"
down_revision = "0163"

SQL = """
ALTER TABLE work_items ADD COLUMN kept_submit jsonb;
ALTER TABLE work_items ADD COLUMN submit_attempts integer NOT NULL DEFAULT 0;
ALTER TABLE work_items ADD COLUMN submit_error text;
ALTER TABLE work_items ADD COLUMN submit_failed_at timestamptz;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("ALTER TABLE work_items DROP COLUMN submit_failed_at, "
               "DROP COLUMN submit_error, DROP COLUMN submit_attempts, "
               "DROP COLUMN kept_submit;")
