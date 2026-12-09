"""The Mac companion's own client and what it has spent (decision 2026-11-02).

StudyBuddy pays for each explanation, so the day's count lives here, survives a restart, and is taken
before the model is called. Only the door writes it and the limits are in the door, so the app role
can neither change a count nor pass a higher limit.

The Mac app is one fixed client this migration seeds, not a dynamic registration: `client_name` is
whatever a caller registers, so it cannot say what a client is. The admin figures leave this client
out, as the dashboard and the alert do, because it is not the student's agent.

Revision ID: 0156
Revises: 0155
"""
import importlib
import re

from alembic import op

revision = "0156"
down_revision = "0155"

SQL = """
CREATE TABLE companion_use (
    day        date NOT NULL,
    student_id uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    used       integer NOT NULL,
    PRIMARY KEY (day, student_id)
);
CREATE TABLE companion_day (day date PRIMARY KEY, used integer NOT NULL);
SELECT private_table('companion_use');
REVOKE ALL ON companion_day FROM public, studybuddy_app;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON companion_use FROM public, studybuddy_app;

-- ok, student (their day is spent) or everyone (StudyBuddy's day is spent). The student's row is taken
-- first and given back if the whole day is spent, so a refused call counts against nobody.
CREATE FUNCTION companion_reserve() RETURNS text AS $$
DECLARE me uuid := nullif(current_setting('studybuddy.student_id', true), '')::uuid;
        today date := (now() AT TIME ZONE 'UTC')::date;
        student_cap constant integer := 40;
        day_cap constant integer := 400;
BEGIN
    IF me IS NULL THEN
        RETURN 'student';
    END IF;
    INSERT INTO public.companion_use AS u (day, student_id, used) VALUES (today, me, 1)
        ON CONFLICT (day, student_id) DO UPDATE SET used = u.used + 1 WHERE u.used < student_cap;
    IF NOT FOUND THEN
        RETURN 'student';
    END IF;
    INSERT INTO public.companion_day AS d (day, used) VALUES (today, 1)
        ON CONFLICT (day) DO UPDATE SET used = d.used + 1 WHERE d.used < day_cap;
    IF NOT FOUND THEN
        UPDATE public.companion_use SET used = used - 1 WHERE day = today AND student_id = me;
        RETURN 'everyone';
    END IF;
    RETURN 'ok';
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION companion_reserve() FROM public;
GRANT EXECUTE ON FUNCTION companion_reserve() TO studybuddy_app;

INSERT INTO oauth_clients (client_id, client_name, redirect_uris) VALUES ('studybuddy-mac', 'StudyBuddy for Mac', '[]');

-- The window's session, so there is one a student and sign-out can end it (Codex, 2026-11-02).
ALTER TABLE sessions ADD COLUMN mac boolean NOT NULL DEFAULT false;
CREATE UNIQUE INDEX sessions_one_mac ON sessions (student_id) WHERE mac;
"""


def _admin_sql(leave_out_mac: bool) -> str:
    """admin_accounts (0120) and admin_health (0121), as those migrations wrote them."""
    sql = ""
    for module, name in (("0120_admin_counts_left_work", "admin_accounts"), ("0121_admin_health", "admin_health")):
        source = importlib.import_module(f"studybuddy_server.migrations.versions.{module}").__dict__
        text = next(v for k, v in source.items() if k.isupper() and isinstance(v, str) and f"CREATE FUNCTION {name}(" in v)
        body = re.search(rf"CREATE FUNCTION {name}\(.*?\$\$ LANGUAGE[^;]*;", text, re.S).group(0)
        body = body.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION")
        body = body.replace("CAREERS_KINDS", source.get("CAREERS_KINDS", ""))
        if leave_out_mac:
            assert "FROM public.connector_tokens t" in body
            body = body.replace("WHERE t.student_id = s.id", "WHERE t.client_id <> 'studybuddy-mac' AND t.student_id = s.id")
        sql += body + "\n"
    return sql


def upgrade() -> None:
    op.execute(SQL)
    op.execute(_admin_sql(leave_out_mac=True))


def downgrade() -> None:
    op.execute(_admin_sql(leave_out_mac=False))
    # Its codes and tokens reference it, so they go first: those grants end with it.
    op.execute("DELETE FROM sessions WHERE mac; "
               "DELETE FROM oauth_codes WHERE client_id = 'studybuddy-mac'; "
               "DELETE FROM connector_tokens WHERE client_id = 'studybuddy-mac'; "
               "DELETE FROM oauth_clients WHERE client_id = 'studybuddy-mac'; "
               "ALTER TABLE sessions DROP COLUMN mac; "
               "DROP FUNCTION companion_reserve(); DROP TABLE companion_day, companion_use")
