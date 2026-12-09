"""The agent path for everyone (decision 2026-10-03): the old path is shelved,
so every account is on the agent path and every new one starts there.

`preferences.agent_path` defaults to true, every row is set, every student
without a preferences row gets one, and a trigger gives each new student
their row at sign-up, so no reader ever sees a missing row as "off".

Revision ID: 0078
Revises: 0077
"""
from alembic import op

revision = "0078"
down_revision = "0077"


def upgrade() -> None:
    op.execute("ALTER TABLE preferences ALTER COLUMN agent_path SET DEFAULT true")
    op.execute("UPDATE preferences SET agent_path = true")
    op.execute("INSERT INTO preferences (student_id) SELECT s.id FROM students s "
               "WHERE NOT EXISTS (SELECT 1 FROM preferences p WHERE p.student_id = s.id)")
    op.execute("""
CREATE FUNCTION preferences_at_sign_up() RETURNS trigger AS $$
BEGIN
    INSERT INTO public.preferences (student_id) VALUES (NEW.id) ON CONFLICT (student_id) DO NOTHING;
    RETURN NEW;
END
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION preferences_at_sign_up() FROM public;
CREATE TRIGGER preferences_at_sign_up AFTER INSERT ON students
    FOR EACH ROW EXECUTE FUNCTION preferences_at_sign_up();
""")


def downgrade() -> None:
    op.execute("DROP TRIGGER preferences_at_sign_up ON students")
    op.execute("DROP FUNCTION preferences_at_sign_up()")
    op.execute("ALTER TABLE preferences ALTER COLUMN agent_path SET DEFAULT false")
