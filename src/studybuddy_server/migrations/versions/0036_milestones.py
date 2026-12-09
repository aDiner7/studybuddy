"""The onboarding funnel is measured, not claimed (decision 2026-09-16).

One row per (student, milestone), written the first time each moment
happens: signed in, Canvas linked, first run finished, feed added, paid,
agent connected. Private to the student. The paid milestone is written
by the webhook, which runs as the billing role, so the write goes
through a SECURITY DEFINER door open to both roles rather than a grant
on the table.

Revision ID: 0036
Revises: 0035
"""
from alembic import op

revision = "0036"
down_revision = "0035"

SQL = """
CREATE TABLE milestones (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    name       text NOT NULL,
    at         timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, name)
);
SELECT private_table('milestones');

-- The app role may record only for the scoped student (the tenant rule,
-- hosted-behavior §2); the billing role has no scope and records `paid`
-- for the account the payment named. session_user, not current_user: the
-- function runs as its owner, which created the roles and so is a member
-- of both.
CREATE OR REPLACE FUNCTION record_milestone(p_student uuid, p_name text) RETURNS boolean AS $$
    INSERT INTO public.milestones (student_id, name)
    SELECT p_student, p_name FROM public.students WHERE id = p_student AND state <> 'deleted'
      AND (studybuddy_student() = p_student OR pg_has_role(session_user, 'studybuddy_billing', 'MEMBER'))
    ON CONFLICT DO NOTHING RETURNING true
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION record_milestone(uuid, text) FROM public;
GRANT EXECUTE ON FUNCTION record_milestone(uuid, text) TO studybuddy_app, studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS record_milestone(uuid, text); DROP TABLE milestones")
