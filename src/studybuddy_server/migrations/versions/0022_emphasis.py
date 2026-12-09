"""Per-course emphasis (decision 2026-09-07): the topics the course keeps
returning to, as counts. Pooled, like the material it is counted over.

Revision ID: 0022
Revises: 0021
"""
from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade() -> None:
    op.execute("""
CREATE TABLE course_emphasis (
    course_id   uuid PRIMARY KEY REFERENCES courses(id) ON DELETE CASCADE,
    topics      jsonb NOT NULL,          -- [{topic, lectures, decks, homework, syllabus, score}], best first
    computed_on date NOT NULL DEFAULT CURRENT_DATE
)""")


def downgrade() -> None:
    op.execute("DROP TABLE course_emphasis")
