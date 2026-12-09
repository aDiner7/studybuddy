"""Per-(student, client) permission scopes (harness item 4,
~/workspace/studybuddy-harness/PERMISSIONS.md, spec 2026-11-04).

`client_scopes` is what one of a student's agents may do through the
connector: the scope names of studybuddy_server.scopes, recorded at consent
and changeable afterwards only by the student in Settings. One row per
(student, client_id); token families rotate under it untouched. Private
to the student, so in their export and gone with their account.

Existing grants are backfilled with the full set: they were made under a
consent that promised the agent could write drafts back, and narrowing
one silently would stop a student's night run the day this ships. The
deny-by-default rule binds every grant made after this migration, whose
consent page offers read-only explicitly.

`agent_calls.scope` is the scope each logged call needed (harness rule 5:
every write-scope call is in the audit log with client, scope, tool,
item and time — the table already kept the other four).

Revision ID: 0163
Revises: 0162
"""
from alembic import op

revision = "0163"
down_revision = "0162"

SQL = """
CREATE TABLE client_scopes (
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    client_id  text NOT NULL,
    scopes     text[] NOT NULL DEFAULT '{}',
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (student_id, client_id)
);
SELECT private_table('client_scopes');
INSERT INTO client_scopes (student_id, client_id, scopes)
SELECT DISTINCT t.student_id, t.client_id,
       ARRAY['read', 'draft', 'careers', 'careers.fill', 'screen', 'events', 'admin']
FROM connector_tokens t
ON CONFLICT DO NOTHING;
ALTER TABLE agent_calls ADD COLUMN scope text;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("ALTER TABLE agent_calls DROP COLUMN scope; DROP TABLE client_scopes")
