"""The student's event log (harness spec EVENTS.md, 2026-11-04).

One append-only `events` row per change an outside agent wakes for — an
item queued or filed, a class hidden or shown, new Careers leads — holding
metadata only: the type, the class's code where there is one, a one-line
summary and a reference, never a body. The id is a bigint identity: it is
the agent's cursor and its dedupe key, monotone in the order events were
published, and StudyBuddy never mutates a published row.

Retention is 30 days. Pruning crosses students, which row-level security
rightly refuses the app role, so `prune_events()` is SECURITY DEFINER like
careers_named_companies (0134): it deletes by age alone and returns how
many went, and studybuddy_app may only execute it.

Revision ID: 0161
Revises: 0160
"""
from alembic import op

revision = "0161"
down_revision = "0160"

UP = """
CREATE TABLE events (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    ts          timestamptz NOT NULL DEFAULT now(),
    type        text NOT NULL
                CHECK (type IN ('work.queued','work.completed','deadline.changed','grade.changed',
                                'courses.changed','careers.lead','account.notice')),
    course      text,
    summary     text NOT NULL,
    ref         text
);
CREATE INDEX events_student_id ON events (student_id, id);
SELECT private_table('events');
CREATE FUNCTION prune_events() RETURNS integer AS $$
DECLARE
    gone integer;
BEGIN
    DELETE FROM events WHERE ts < now() - interval '30 days';
    GET DIAGNOSTICS gone = ROW_COUNT;
    RETURN gone;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION prune_events() FROM public;
GRANT EXECUTE ON FUNCTION prune_events() TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION prune_events(); DROP TABLE events")
