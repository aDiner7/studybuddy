"""A read-only door for the CRM pull (task crm-twenty-sync).

Ariel's Mac pulls new signups into a local Twenty CRM. The app role cannot
list students (row-level security keys every private read on one student),
and nothing hosted should carry a CRM concern. So this adds the one door the
pull needs and a role that may open only it:

- `studybuddy_crm_reader`: a NOLOGIN group role, like `studybuddy_billing` (0023). Its
  login is minted out of band from STUDYBUDDY_CRM_ROLE_PASSWORD, the way
  studybuddy_app_login and studybuddy_billing_login are (db.migrate). It has USAGE on
  the schema and EXECUTE on the one function below -- no table grants, so a
  leak of its credentials reads nothing but the six columns the door returns.
- `crm_signups(p_since, p_limit)`: SECURITY DEFINER, so it runs as the owner
  and reads across students past RLS, but returns ONLY the CRM fields
  (student_id, email, name, school, instagram, created_at), ordered by
  (created_at, id) so the Mac can keyset-page with a stored cursor. `p_since`
  is inclusive (NULL means from the beginning); the caller skips the rows it
  has already handled by the full (created_at, id) tuple. search_path is
  pinned, as every door's is.

Additive only: no existing table, policy or grant changes.

Revision ID: 0135
Revises: 0134
"""
from alembic import op

revision = "0135"
down_revision = "0134"

UP = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'studybuddy_crm_reader') THEN
        CREATE ROLE studybuddy_crm_reader NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO studybuddy_crm_reader;

CREATE FUNCTION crm_signups(p_since timestamptz, p_limit integer)
RETURNS TABLE (student_id uuid, email text, name text, school text,
               instagram text, created_at timestamptz) AS $$
    SELECT s.id, s.email, s.name, u.name, p.instagram, s.created_at
      FROM public.students s
      LEFT JOIN public.universities u ON u.id = s.university_id
      LEFT JOIN public.preferences  p ON p.student_id = s.id
     WHERE p_since IS NULL OR s.created_at >= p_since
     ORDER BY s.created_at, s.id
     LIMIT p_limit
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION crm_signups(timestamptz, integer) FROM public;
GRANT EXECUTE ON FUNCTION crm_signups(timestamptz, integer) TO studybuddy_crm_reader;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    # Roles are cluster-wide, so (like studybuddy_app and studybuddy_billing) the group
    # role is left in place: other databases on the cluster may still hold
    # grants to it. Dropping the function leaves the reader able to do nothing.
    op.execute(
        "DROP FUNCTION crm_signups(timestamptz, integer); "
        "REVOKE USAGE ON SCHEMA public FROM studybuddy_crm_reader"
    )
