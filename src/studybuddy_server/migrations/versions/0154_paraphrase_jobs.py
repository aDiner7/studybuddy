"""The landing page's rewriter (decision 2026-10-27): a visitor's paragraph waits here for the paraphraser's own
machine, which writes the rewrite back. Shared, not a student's: nobody is signed in, and no address or other
mark of who asked is kept. The paraphraser deletes a job an hour after it was asked.

Revision ID: 0154
Revises: 0153
"""
from alembic import op

revision = "0154"
down_revision = "0153"

UP = """
CREATE TABLE paraphrase_jobs (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    input       text NOT NULL CHECK (length(input) BETWEEN 1 AND 600),
    state       text NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'failed')),
    output      text,
    created_at  timestamptz NOT NULL DEFAULT now(),
    started_at  timestamptz,
    finished_at timestamptz
);
CREATE INDEX paraphrase_jobs_queued ON paraphrase_jobs (created_at) WHERE state = 'queued';
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE paraphrase_jobs")
