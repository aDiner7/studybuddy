"""The course a snapshot belongs to is a column set from the endpoint that
fetched it, never read back out of the payload: Canvas payloads are data,
and a malformed one must not abort the night's reconciliation.

Revision ID: 0007
Revises: 0006
"""
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("ALTER TABLE canvas_snapshots ADD COLUMN course_canvas_id bigint")
    op.execute("CREATE INDEX canvas_snapshots_course ON canvas_snapshots (student_id, endpoint, course_canvas_id)")


def downgrade() -> None:
    op.execute("ALTER TABLE canvas_snapshots DROP COLUMN course_canvas_id")
