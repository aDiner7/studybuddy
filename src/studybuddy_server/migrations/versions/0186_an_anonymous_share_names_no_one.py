"""An anonymous share names no one (deepsec, 2026-11-21): `open_shared_notes` hid the first name but still
returned the sharer's referral code, and the page's sign-up button went to /r/{code}, whose welcome page
shows the sharer's first name. An anonymous share now returns no code, so the page sends a classmate to
/signup and credits no one (Ari, 2026-11-21).

Revision ID: 0186
Revises: 0185
"""
import importlib

from alembic import op

revision = "0186"
down_revision = "0185"

UP = """
CREATE OR REPLACE FUNCTION open_shared_notes(p_token text)
RETURNS TABLE (title text, chapter text, content text, quiz jsonb, first_name text, referral_code text) AS $$
    UPDATE public.shared_notes n SET views = n.views + 1
      FROM public.submissions s
      JOIN public.work_items w ON w.id = s.item_id
      JOIN public.students st ON st.id = s.student_id
     WHERE n.token = p_token AND n.revoked_at IS NULL AND s.id = n.submission_id
       AND s.kind = 'notes' AND w.kind = 'notes' AND st.state <> 'deleted'
    RETURNING w.title, s.meta->>'chapter', s.content, coalesce(s.meta->'quiz', '[]'::jsonb),
              CASE WHEN n.anonymous THEN NULL ELSE nullif(split_part(btrim(st.name), ' ', 1), '') END,
              CASE WHEN n.anonymous THEN NULL ELSE st.referral_code END;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    sql = importlib.import_module("studybuddy_server.migrations.versions.0095_shared_notes").SQL
    body = sql[sql.index("CREATE FUNCTION open_shared_notes"):sql.index("REVOKE ALL ON FUNCTION open_shared_notes")]
    op.execute(body.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))
