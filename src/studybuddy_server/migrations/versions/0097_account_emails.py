"""Account emails (Ari, 2026-10-08): StudyBuddy mails a student about their own account, never news.

`emails_sent`: one row per student and kind, so each email goes once, written by the worker
as the owner: claimed before the send, `sent_at` stamped when Resend took it. A claim left
unstamped (a crash, an answer lost) is retried under the same idempotency key for a day. `token`
is the attempt holding the claim: each attempt takes a new one, and an outcome is written only
under its own, so a stale worker's write changes nothing. `to_addr`, `subject` and `body` are the email as first
sent: a retry sends it word for word under the same idempotency key. `students.emails_off`: the student's stop link, set through `stop_emails`, the
only door the app has to it.

Revision ID: 0097
Revises: 0096
"""
from alembic import op

revision = "0097"
down_revision = "0096"


def upgrade() -> None:
    op.execute("""
ALTER TABLE students ADD COLUMN emails_off boolean NOT NULL DEFAULT false;
CREATE TABLE emails_sent (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind       text NOT NULL,
    claimed_at timestamptz NOT NULL DEFAULT now(),
    sent_at    timestamptz,
    token      uuid NOT NULL DEFAULT gen_random_uuid(),
    to_addr    text NOT NULL,
    subject    text NOT NULL,
    body       text NOT NULL,
    PRIMARY KEY (student_id, kind)
);
SELECT private_table('emails_sent');
CREATE FUNCTION stop_emails(p_student uuid) RETURNS void AS $$
    UPDATE public.students SET emails_off = true WHERE id = p_student;
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION stop_emails(uuid) FROM public;
GRANT EXECUTE ON FUNCTION stop_emails(uuid) TO studybuddy_app;
""")


def downgrade() -> None:
    op.execute("DROP FUNCTION stop_emails(uuid); DROP TABLE emails_sent; ALTER TABLE students DROP COLUMN emails_off")
