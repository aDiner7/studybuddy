"""A renewal is matched by Stripe's customer id, not only by the email on
the card (2026-09-15).

The trial's first payment was held: the student signed in with the school
address and paid from the personal one. The subscribe button now names
the account, but a renewal invoice carries no reference of its own, so
every month would be held again. Stripe's customer id rides on the
checkout and on every invoice; the first match writes it down and
renewals match on it. A held payment remembers the customer so a claim
links it too.

Revision ID: 0034
Revises: 0033
"""
from alembic import op

revision = "0034"
down_revision = "0033"

SQL = """
CREATE TABLE stripe_customers (
    customer   text PRIMARY KEY,
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    linked_at  timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('stripe_customers');
ALTER TABLE held_payments ADD COLUMN customer text;

-- The billing role's two doors: the first match writes the customer
-- down and a later one never rewrites it; a renewal looks it up.
CREATE OR REPLACE FUNCTION link_customer(p_customer text, p_student uuid) RETURNS void AS $$
    INSERT INTO public.stripe_customers (customer, student_id) VALUES (p_customer, p_student)
    ON CONFLICT (customer) DO NOTHING
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
CREATE OR REPLACE FUNCTION student_by_customer(p_customer text) RETURNS uuid AS $$
    SELECT c.student_id FROM public.stripe_customers c JOIN public.students s ON s.id = c.student_id
    WHERE c.customer = p_customer AND s.state <> 'deleted'
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION link_customer(text, uuid), student_by_customer(text) FROM public;
GRANT EXECUTE ON FUNCTION link_customer(text, uuid), student_by_customer(text) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION link_customer(text, uuid), student_by_customer(text); "
               "ALTER TABLE held_payments DROP COLUMN customer; DROP TABLE stripe_customers")
