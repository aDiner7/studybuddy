"""A student's own LinkedIn connections, from the data export they downloaded and gave their agent (decision
2026-10-08, StudyBuddy Careers; Ari 2026-10-10: stored per student). Only that student's: private_table's row
security, never shown to another student, never looked up or added to, deleted with the account.

An import is staged and switched in whole (Codex, 2026-10-10): `connection_imports` is one row per import the
student started (how many batches, which arrived, when it finished); its rows sit in `connections` with `live`
false until its last batch lands, then one transaction makes them live and drops the old set. One import at a
time: starting another drops the unfinished one. `archetype` is careers_contacts.classify's word.

Revision ID: 0101
Revises: 0100
"""
from alembic import op

revision = "0101"
down_revision = "0100"

UP = """
CREATE TABLE connection_imports (
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    upload      uuid NOT NULL,
    batches     int  NOT NULL CHECK (batches BETWEEN 1 AND 150),
    received    int[] NOT NULL DEFAULT '{}',
    started_at  timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    PRIMARY KEY (student_id, upload)
);
-- One unfinished import a student (Codex, 2026-10-10): two started at once cannot both stand.
CREATE UNIQUE INDEX connection_imports_one_open ON connection_imports (student_id) WHERE finished_at IS NULL;
SELECT private_table('connection_imports');
CREATE TABLE connections (
    student_id   uuid NOT NULL,
    contact_key  text NOT NULL,
    first        text NOT NULL,
    last         text NOT NULL DEFAULT '',
    company      text NOT NULL DEFAULT '',
    company_key  text NOT NULL DEFAULT '',
    position     text NOT NULL DEFAULT '',
    connected_on date,
    email        text,
    profile_url  text,
    archetype    text NOT NULL,
    upload       uuid NOT NULL,
    live         boolean NOT NULL DEFAULT false,
    PRIMARY KEY (student_id, upload, contact_key),
    -- A row belongs to its import and goes with it: dropping an import, or the student, drops its rows.
    FOREIGN KEY (student_id, upload) REFERENCES connection_imports (student_id, upload) ON DELETE CASCADE
);
CREATE INDEX connections_company ON connections (student_id, company_key) WHERE live;
SELECT private_table('connections');
"""


# The billing purge deletes students too (Codex, 2026-10-10): it takes each one's connections lock first, by id in
# order, the key careers_contacts.lock uses, so it waits for an import as account.delete_account does.
PURGE = """
CREATE OR REPLACE FUNCTION purge_accounts(p_today date) RETURNS integer AS $$
DECLARE ids uuid[]; n integer;
BEGIN
    -- The students to purge, captured once; each one's lock in id order; then only they are deleted, rechecked.
    -- One who became eligible after the capture waits for the next purge (Codex, 2026-10-10).
    SELECT coalesce(array_agg(id ORDER BY id), '{}') INTO ids FROM public.students
    WHERE state = 'expired' AND expires_on IS NOT NULL AND expires_on < p_today - 30;
    PERFORM pg_advisory_xact_lock(hashtextextended('studybuddy.connections:' || CAST(x AS text), 0))
    FROM unnest(ids) WITH ORDINALITY AS u(x, o) ORDER BY o;
    WITH d AS (DELETE FROM public.students
               WHERE id = ANY(ids) AND state = 'expired' AND expires_on IS NOT NULL AND expires_on < p_today - 30
               RETURNING 1)
    SELECT count(*)::integer INTO n FROM d;
    RETURN n;
END
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""
PURGE_BEFORE = """
CREATE OR REPLACE FUNCTION purge_accounts(p_today date) RETURNS integer AS $$
    WITH d AS (DELETE FROM public.students
               WHERE state = 'expired' AND expires_on IS NOT NULL AND expires_on < p_today - 30 RETURNING 1)
    SELECT count(*)::integer FROM d
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute(UP)
    op.execute(PURGE)


def downgrade() -> None:
    op.execute(PURGE_BEFORE)
    op.execute("DROP TABLE connections; DROP TABLE connection_imports")
