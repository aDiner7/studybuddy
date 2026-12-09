"""The webhook may resolve a payer by account, not only by email
(2026-09-15).

The trial's student signed in with the school address and paid Stripe
with the personal one; the webhook matched nobody and the account stayed
unpaid while the money was taken. The subscribe button now carries the
account that pressed it, so the billing role needs a door that turns an
account id into a live student, as `student_by_email` does for an
address.

Revision ID: 0033
Revises: 0032
"""
from alembic import op

revision = "0033"
down_revision = "0032"

SQL = """
CREATE OR REPLACE FUNCTION student_by_id(p_id uuid) RETURNS uuid AS $$
    SELECT id FROM public.students WHERE id = p_id AND state <> 'deleted'
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION student_by_id(uuid) FROM public;
GRANT EXECUTE ON FUNCTION student_by_id(uuid) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS student_by_id(uuid)")
