"""Study material carries StudyBuddy's mark (Ari, 2026-11-14).

A notes or mock paper's PDF and Word are built once and kept in submission_files, so one built before the mark
would be served without it for good (Codex, 2026-11-14). This drops those kept files once; the next download
builds them again, with the mark. Homework, resumes and letters are not touched: they stay plain.

Revision ID: 0175
Revises: 0174
"""
from alembic import op

revision = "0175"
down_revision = "0174"


def upgrade() -> None:
    op.execute("DELETE FROM submission_files f USING submissions s JOIN work_items w ON w.id = s.item_id "
               "WHERE s.id = f.submission_id AND f.format IN ('pdf', 'docx') "
               "AND s.kind IN ('notes', 'mock_exam') AND w.kind IN ('notes', 'mock_exam')")


def downgrade() -> None:
    pass                                       # a dropped file is built again on its next download
