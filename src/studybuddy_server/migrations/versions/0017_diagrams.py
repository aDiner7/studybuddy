"""Rendered Mermaid diagrams, cached by source (hosted-behavior §9 rule 3).
A render is a headless browser run; the same diagram in the PDF, the Word
file and the Doc is rendered once.

Revision ID: 0017
Revises: 0016
"""
from alembic import op

revision = "0017"
down_revision = "0016"

SQL = """
CREATE TABLE diagram_cache (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    source_hash text NOT NULL,
    png         bytea NOT NULL,
    rendered_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, source_hash)
);
SELECT private_table('diagram_cache');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE diagram_cache")
