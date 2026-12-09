"""An expired account's agent is told why, not handed a dead login (Ari, 2026-11-17).

`connector_student` resolves a token only for a waitlist or active account, so the night that expired a free week
turned the agent's next call into a bare 401, which Muse read as "login expired" and told the student to reconnect.
`expired_connector_student` resolves the same token, on the same checks, for an expired account only; the /mcp route
uses it after `connector_student` refuses, and answers every tool with the three-friends rule and the student's
link. It opens nothing else: no tool runs for that account.

Access tokens live an hour, so an expired account's refresh token keeps working too (Codex pass 1: by morning the
agent had a bare 401 again). `refresh_student` and `refresh_grace_student` accept an expired account on the same
revocation, generation and family checks; the access token they issue still resolves only through
`expired_connector_student`, so it reaches the locked answer and nothing else (the careers door and every other
`connector_student` caller still refuse it).

The admin's End access sets the same `expired` state, and its point is that the agent loses StudyBuddy (Ari,
2026-10-04). So End access marks the account, `students.access_ended`, in the same update, and the expired door and
both refresh doors refuse a marked account at use: a token or code issued before End access, or in the gap between
/oauth/authorize's check and its code (Codex, train 82 pass 2), reaches nothing. A trigger clears the mark whenever
the account leaves `expired`, so an account ended and then restored by any path (Give time, Stripe, three friends)
and later expired by the night hears the friends rule like anyone else. Accounts already ended when this runs are
marked if they are expired and have any `end` on record: the audit rows are written apart from the state change, so
their order proves nothing, and the mark fails closed (such an account gets the 401 it gets today).

Revision ID: 0179
Revises: 0178
"""
from alembic import op

revision = "0179"
down_revision = "0178"

UP = r"""
ALTER TABLE students ADD COLUMN access_ended boolean NOT NULL DEFAULT false;

CREATE FUNCTION access_ended_clears() RETURNS trigger AS $$
BEGIN
    IF NEW.state <> 'expired' THEN NEW.access_ended := false; END IF;
    RETURN NEW;
END $$ LANGUAGE plpgsql SET search_path = public, pg_temp;
CREATE TRIGGER access_ended_clears BEFORE INSERT OR UPDATE ON students
    FOR EACH ROW EXECUTE FUNCTION access_ended_clears();

CREATE FUNCTION expired_connector_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'access' AND NOT t.revoked
      AND t.expires_at > now() AND st.state = 'expired' AND NOT st.access_ended
      AND t.generation = st.auth_generation
      AND NOT EXISTS (SELECT 1 FROM public.revoked_families f WHERE f.family = t.family)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
REVOKE ALL ON FUNCTION expired_connector_student(text) FROM public;
GRANT EXECUTE ON FUNCTION expired_connector_student(text) TO studybuddy_app;
"""

REFRESH = """
CREATE OR REPLACE FUNCTION refresh_student(p_hash text) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'refresh' AND NOT t.revoked
      AND t.expires_at > now() AND {states}
      AND t.generation = st.auth_generation
      AND NOT EXISTS (SELECT 1 FROM public.revoked_families f WHERE f.family = t.family)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION refresh_grace_student(p_hash text, p_window interval) RETURNS uuid AS $$
    SELECT t.student_id FROM public.connector_tokens t JOIN public.students st ON st.id = t.student_id
    WHERE t.token_hash = p_hash AND t.kind = 'refresh' AND t.revoked
      AND t.rotated_at > now() - p_window
      AND t.expires_at > now() AND {states}
      AND t.generation = st.auth_generation
      AND NOT EXISTS (SELECT 1 FROM public.revoked_families f WHERE f.family = t.family)
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
"""


END_ACCESS = """
CREATE OR REPLACE FUNCTION admin_end_access(p_student uuid) RETURNS boolean AS $$
BEGIN
    UPDATE public.students SET state = 'expired', expires_on = CURRENT_DATE{gen}
     WHERE id = p_student AND state IN ('active', 'waitlist');
    IF NOT FOUND THEN RETURN false; END IF;
    -- The page says "your free trial ended on" the trial's own date: it ended today.
    UPDATE public.payments SET expires_on = CURRENT_DATE
     WHERE student_id = p_student AND product = 'trial' AND expires_on > CURRENT_DATE;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""

ENDED_BEFORE = """
UPDATE students s SET access_ended = true
 WHERE s.state = 'expired' AND EXISTS (SELECT 1 FROM admin_actions e WHERE e.target = s.id AND e.action = 'end');
"""

OPEN = "st.state IN ('waitlist', 'active') OR (st.state = 'expired' AND NOT st.access_ended)"
SHUT = "st.state IN ('waitlist', 'active')"


def upgrade() -> None:
    op.execute(UP + REFRESH.format(states=f"({OPEN})") + END_ACCESS.replace("{gen}", ", access_ended = true")
               + ENDED_BEFORE)


def downgrade() -> None:
    op.execute(REFRESH.format(states=SHUT) + END_ACCESS.replace("{gen}", "")
               + "DROP FUNCTION expired_connector_student(text);"
               + "DROP TRIGGER access_ended_clears ON students; DROP FUNCTION access_ended_clears();"
               + "ALTER TABLE students DROP COLUMN access_ended")
