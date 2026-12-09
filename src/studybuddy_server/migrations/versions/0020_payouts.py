"""Referral payouts (decision 2026-09-07): the student names how to be
paid; the admin sees what is owed, records a payout, and the ledger moves
to paid. Money moves by hand; the record does not.

Revision ID: 0020
Revises: 0019
"""
from alembic import op

revision = "0020"
down_revision = "0019"

SQL = """
ALTER TABLE student_facts ADD COLUMN payout_handle text;     -- "Venmo @name", "Zelle 555-..."

-- The admin's view of every owed bounty: never a student's own scope.
CREATE OR REPLACE FUNCTION owed_referrals()
RETURNS TABLE (referral_id uuid, referrer_email text, payout_handle text, referred_email text,
               amount_cents integer, status text, created_at timestamptz, paid_at timestamptz) AS $$
    SELECT r.id, s.email, f.payout_handle, t.email, r.amount_cents, r.status, r.created_at, r.paid_at
    FROM public.referrals r
    JOIN public.students s ON s.id = r.student_id
    LEFT JOIN public.student_facts f ON f.student_id = s.id
    JOIN public.students t ON t.id = r.referred_student_id
    ORDER BY r.status DESC, r.created_at
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION mark_referral_paid(p_id uuid) RETURNS boolean AS $$
    UPDATE public.referrals SET status = 'paid', paid_at = now() WHERE id = p_id AND status = 'owed'
    RETURNING true
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION owed_referrals(), mark_referral_paid(uuid) FROM public;
GRANT EXECUTE ON FUNCTION owed_referrals(), mark_referral_paid(uuid) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION owed_referrals(), mark_referral_paid(uuid); "
               "ALTER TABLE student_facts DROP COLUMN payout_handle")
