"""The missing-work email (decision 2026-11-28): StudyBuddy mails a student, at most once a day, the work Canvas newly
marks missing.

`missing_watch`: when StudyBuddy first scanned the student. Only work due after `since` is news; anything due before is
the backlog, recorded (`baseline` marks what the first scan found) and never mailed.
`missing_alerts`: one row per assignment StudyBuddy has seen missing, so each is named in an email once, ever;
`digest_day` is the day of the email that named it, NULL until one does. `missing_digests`: one email a student a
day (a rolling day from when the last one went, or was last tried if no answer came), claimed before the send and stamped when Resend takes it, as emails_sent is (0097): a retry sends the same
body under the same key, an outcome is written only under its attempt's `token`.

Revision ID: 0192
Revises: 0191
"""
from alembic import op

revision = "0192"
down_revision = "0191"

UP = """
CREATE TABLE missing_watch (
    student_id uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    since      timestamptz NOT NULL DEFAULT now()
);
SELECT private_table('missing_watch');
CREATE TABLE missing_alerts (
    student_id       uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course_canvas_id bigint NOT NULL,
    assignment_id    bigint NOT NULL,
    first_seen_at    timestamptz NOT NULL DEFAULT now(),
    baseline         boolean NOT NULL DEFAULT false,
    digest_day       date,
    PRIMARY KEY (student_id, course_canvas_id, assignment_id)
);
SELECT private_table('missing_alerts');
CREATE TABLE missing_digests (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    day        date NOT NULL,
    claimed_at timestamptz NOT NULL DEFAULT now(),
    tried_at   timestamptz NOT NULL DEFAULT now(),   -- the last attempt: Resend may have taken it unanswered
    sent_at    timestamptz,
    given_up_at timestamptz,          -- no answer in 23 hours: kept, never resent, still holding the day
    token      uuid NOT NULL DEFAULT gen_random_uuid(),
    claim_id   uuid NOT NULL DEFAULT gen_random_uuid(),  -- the idempotency key's: fixed for the claim, unlike token
    to_addr    text NOT NULL,
    subject    text NOT NULL,
    body       text NOT NULL,
    PRIMARY KEY (student_id, day)
);
SELECT private_table('missing_digests');
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP TABLE missing_digests; DROP TABLE missing_alerts; DROP TABLE missing_watch")
