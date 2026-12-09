"""The activation rate, for the admin dashboard (G2 activation, 2026-10-22).

`admin_activation(p_days, p_now)` is one row: how many accounts signed up in
the last `p_days`, and how many of those had a first artifact (any
submission) within 24 hours of signing up. The billing role's, as the other
admin doors are (0059): the web role cannot execute it, so a bug in a
student's page cannot count the cohort. Counts only; never a title or the
work.

Revision ID: 0143
Revises: 0142
"""
from alembic import op

revision = "0143"
down_revision = "0142"

UP = """
CREATE FUNCTION admin_activation(p_days integer DEFAULT 30, p_now timestamptz DEFAULT now())
RETURNS TABLE (signups integer, activated integer) AS $$
    WITH cohort AS (
        SELECT s.id, s.created_at FROM public.students s
        WHERE s.state <> 'deleted'
          AND s.created_at > p_now - make_interval(days => p_days)
          AND s.created_at <= p_now
    )
    SELECT count(*)::integer AS signups,
           count(*) FILTER (WHERE EXISTS (
               SELECT 1 FROM public.submissions sub
                WHERE sub.student_id = cohort.id
                  AND sub.created_at <= cohort.created_at + interval '24 hours'
                  AND sub.created_at <= p_now))::integer AS activated
      FROM cohort
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION admin_activation(integer, timestamptz) FROM public;
GRANT EXECUTE ON FUNCTION admin_activation(integer, timestamptz) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_activation(integer, timestamptz)")
