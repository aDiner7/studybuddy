"""The Mac app's link and the runs a student's agent drives through it (decision 2026-11-02, the
student's agent drives the Mac through the connector).

A link is the one WebSocket a signed-in Mac app holds: its generation changes with every new socket,
and its lease runs out unless the machine holding it renews it while it is still live. A run is one
Allow on the Mac, bound to the student, the link's generation and the connector grant (token family)
that asked; it starts as a pending start and records how that ended. Nothing of the screen is stored.

Revision ID: 0157
Revises: 0156
"""
from alembic import op

revision = "0157"
down_revision = "0156"

SQL = """
CREATE TABLE companion_links (
    student_id  uuid PRIMARY KEY REFERENCES students(id) ON DELETE CASCADE,
    generation  uuid NOT NULL,
    machine_id  text NOT NULL,
    lease_until timestamptz NOT NULL,
    mac_family  uuid NOT NULL                      -- the Mac sign-in that opened it: its authority is this link's
);
SELECT private_table('companion_links');

CREATE TABLE companion_runs (
    start_id    uuid PRIMARY KEY,
    student_id  uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    family      uuid NOT NULL,                     -- the connector grant that asked
    generation  uuid NOT NULL,                     -- the link it was asked on
    created_at  timestamptz NOT NULL DEFAULT now(),
    deadline    timestamptz NOT NULL,              -- the card's 90 seconds
    outcome     text NOT NULL DEFAULT 'waiting'
                CHECK (outcome IN ('waiting', 'allowed', 'denied', 'expired', 'locked', 'refused')),
    shown       boolean NOT NULL DEFAULT false,    -- a card the student saw: only these count to the hold-off
    run_id      uuid UNIQUE,
    decided_at  timestamptz,
    ended_at    timestamptz
);
CREATE INDEX companion_runs_student ON companion_runs (student_id, created_at);
-- One active run and one waiting start per student, whatever two machines do at once.
CREATE UNIQUE INDEX companion_runs_one_active ON companion_runs (student_id) WHERE outcome = 'allowed' AND ended_at IS NULL;
CREATE UNIQUE INDEX companion_runs_one_waiting ON companion_runs (student_id) WHERE outcome = 'waiting';
SELECT private_table('companion_runs');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP TABLE companion_runs, companion_links")
