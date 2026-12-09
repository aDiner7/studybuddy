"""The weekly check-in (G5, the hours-saved metric).

check_ins: one row a student a week, written when StudyBuddy asks ("about how
many hours did StudyBuddy save you this week?" and "are your grades steady, up,
or down?") and filled in when the student answers the one-click link. The
row is private to the student, so it is in their export and goes with their
account. The admin reads the weekly average and the response rate as the
billing role, through a SECURITY DEFINER door, the same way the accounts
list reads across students.

Revision ID: 0135
Revises: 0134
"""
from alembic import op

revision = '0140'
down_revision = '0139'

UP = """
CREATE TABLE check_ins (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    week        date NOT NULL,                 -- the Monday of the week the check-in asks about
    hours_saved numeric(6, 1) CHECK (hours_saved IS NULL OR hours_saved BETWEEN 0 AND 168),
    grades      text NOT NULL DEFAULT '' CHECK (grades IN ('', 'up', 'steady', 'down')),
    asked_at    timestamptz NOT NULL DEFAULT now(),
    answered_at timestamptz,
    PRIMARY KEY (student_id, week)
);
SELECT private_table('check_ins');

-- The weekly average and the response rate, across every student, for the admin page. Owned by the
-- migration role, so it reads past row-level security the way admin_accounts does; granted to the
-- billing role the admin pages use. Answered means at least one of the two questions came back.
CREATE FUNCTION admin_checkin_metrics(p_weeks integer DEFAULT 12)
RETURNS TABLE (week date, asked bigint, answered bigint, avg_hours numeric, up bigint, steady bigint, down bigint) AS $$
    SELECT week,
           count(*) AS asked,
           count(answered_at) AS answered,
           round(avg(hours_saved) FILTER (WHERE hours_saved IS NOT NULL), 1) AS avg_hours,
           count(*) FILTER (WHERE grades = 'up') AS up,
           count(*) FILTER (WHERE grades = 'steady') AS steady,
           count(*) FILTER (WHERE grades = 'down') AS down
      FROM public.check_ins
     WHERE week > CURRENT_DATE - (greatest(p_weeks, 1) * 7)
     GROUP BY week
     ORDER BY week DESC
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION admin_checkin_metrics(integer) FROM public;
GRANT EXECUTE ON FUNCTION admin_checkin_metrics(integer) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_checkin_metrics(integer); DROP TABLE check_ins")
