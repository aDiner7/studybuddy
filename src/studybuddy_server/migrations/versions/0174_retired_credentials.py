"""What StudyBuddy for Mac and the landing page's rewriter left behind opens nothing and keeps nothing.

Decisions 2026-11-15 (StudyBuddy for Mac is deleted; the paraphraser is deleted) took the routes away and kept the
tables. Codex, the same day: the Mac window's sessions stayed good for twelve hours and its grants refreshable,
and the worker that emptied paraphrase_jobs each hour was gone. So a Mac session resolves to nobody from here
on, whatever an old machine writes during the deploy, and what is there now is ended: the Mac sessions, codes
and grants, and visitors' paragraphs. No table and no column is dropped.

Codex's second pass: an old machine could still write a Mac code or token, or queue a paragraph, after a
one-time purge, and a refresh inside its two-minute grace could bring a revoked grant back. So the database
refuses the writes itself. The `studybuddy-mac` client's row goes, and both tables that name a client hold a foreign
key to it, so no code or token for it can be written by any path or any version of the app. The app's role
loses INSERT on paraphrase_jobs before the table is emptied, under a lock that waits out a write in flight.

Codex's third pass: a code or token committed between the purge and the client row's delete would make the
foreign key refuse that delete and roll the whole migration back. Both credential tables are locked against
writers first, to the end of the transaction: a write in flight is waited out, and one that arrives waits for
the commit and then finds no client.

Codex's fourth pass: oauth.revoke_all deletes a Mac session and then writes the codes and tokens, so locking
the credential tables before reaching for that session could deadlock with it. sessions is locked first, in
revoke_all's own order: the migration takes nothing until a disconnect in flight has finished.

Revision ID: 0174
Revises: 0173
"""
from alembic import op

revision = "0174"
down_revision = "0173"

SESSION = """
CREATE OR REPLACE FUNCTION session_student(p_hash text)
RETURNS uuid AS $$
    SELECT s.student_id
    FROM public.sessions s JOIN public.students st ON st.id = s.student_id
    WHERE s.token_hash = p_hash
      AND s.expires_at > now()
      AND st.state <> 'deleted'{mac}
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
"""

PURGE = """
LOCK TABLE sessions, oauth_codes, connector_tokens IN SHARE ROW EXCLUSIVE MODE;
DELETE FROM sessions WHERE mac;
DELETE FROM oauth_codes WHERE client_id = 'studybuddy-mac';
DELETE FROM connector_tokens WHERE client_id = 'studybuddy-mac';
DELETE FROM oauth_clients WHERE client_id = 'studybuddy-mac';
LOCK TABLE paraphrase_jobs IN ACCESS EXCLUSIVE MODE;
REVOKE INSERT ON paraphrase_jobs FROM studybuddy_app;
DELETE FROM paraphrase_jobs;
"""


def upgrade() -> None:
    op.execute(SESSION.format(mac="\n      AND NOT s.mac"))
    op.execute(PURGE)


def downgrade() -> None:
    op.execute(SESSION.format(mac=""))
    op.execute("GRANT INSERT ON paraphrase_jobs TO studybuddy_app")
    op.execute("INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES ('studybuddy-mac', 'StudyBuddy for Mac', '[]')")
