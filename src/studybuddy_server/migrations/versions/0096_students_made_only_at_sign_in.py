"""A student row is made only by the sign_in door (Codex, 2026-10-06).

0001 left studybuddy_app table-wide INSERT on students, though every account is
made by `sign_in` (SECURITY DEFINER). With it, the app role could delete a
referred student and put the same id back with `referred_by` set, counting a
shared chapter's sign-up again (0095). The app code never inserts a student;
this takes the grant away.

Revision ID: 0096
Revises: 0095
"""
from alembic import op

revision = "0096"
down_revision = "0095"


def upgrade() -> None:
    op.execute("REVOKE INSERT ON students FROM studybuddy_app")


def downgrade() -> None:
    op.execute("GRANT INSERT ON students TO studybuddy_app")
