"""A refresh token used twice within a short window is the same client retrying, not a thief (decision
2026-10-14): the consumed token records when it was rotated, and a SECURITY DEFINER door admits it again
until the window closes, only for a live grant.

Revision ID: 0119
Revises: 0117
"""
from alembic import op

revision = "0119"
down_revision = "0117"

UP = """
ALTER TABLE connector_tokens ADD COLUMN rotated_at timestamptz;

CREATE OR REPLACE FUNCTION refresh_grace_student(p_hash text, p_window interval) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'refresh' AND t.revoked
      AND t.rotated_at > now() - p_window
      AND t.expires_at > now() AND st.state IN ('waitlist', 'active')
      AND t.generation = st.auth_generation
      AND NOT EXISTS (SELECT 1 FROM public.revoked_families f WHERE f.family = t.family)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION refresh_grace_student(text, interval) FROM public;
GRANT EXECUTE ON FUNCTION refresh_grace_student(text, interval) TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION refresh_grace_student(text, interval); ALTER TABLE connector_tokens DROP COLUMN rotated_at")
