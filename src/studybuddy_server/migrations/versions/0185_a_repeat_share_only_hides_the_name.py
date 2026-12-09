"""A repeat share only ever hides the name (train 93 review, P2): a chapter already shared with the student's first
name, then shared again with anonymous asked, keeps its link and stops showing the name. A repeat share never puts a
hidden name back. Before, `share_notes` did nothing on a live link and the agent told the student the name was gone.

Revision ID: 0185
Revises: 0184
"""
import importlib

from alembic import op

revision = "0185"
down_revision = "0184"

UP = """
CREATE OR REPLACE FUNCTION share_notes(p_submission uuid, p_anonymous boolean, p_token text) RETURNS text AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        live text;
BEGIN
    IF me IS NULL OR NOT EXISTS (
        SELECT 1 FROM public.submissions s JOIN public.work_items w ON w.id = s.item_id
         WHERE s.id = p_submission AND s.student_id = me AND s.kind = 'notes' AND w.kind = 'notes') THEN
        RETURN NULL;
    END IF;
    INSERT INTO public.shared_notes (student_id, submission_id, token, anonymous)
    VALUES (me, p_submission, p_token, p_anonymous)
    ON CONFLICT (submission_id) WHERE revoked_at IS NULL
    DO UPDATE SET anonymous = public.shared_notes.anonymous OR EXCLUDED.anonymous;
    SELECT token INTO live FROM public.shared_notes WHERE submission_id = p_submission AND revoked_at IS NULL;
    RETURN live;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    sql = importlib.import_module("studybuddy_server.migrations.versions.0095_shared_notes").SQL
    body = sql[sql.index("CREATE FUNCTION share_notes"):sql.index("REVOKE ALL ON FUNCTION share_notes")]
    op.execute(body.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))
