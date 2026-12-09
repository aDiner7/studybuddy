"""The admin dashboard acts, and writes down what it did (decision 2026-09-30, slice 2).

`admin_actions` is the log: who, what, which account, when. It keeps the
account by id alone and never a message's text, so an account that is
deleted leaves its number and nothing else.

Three doors, the billing role's as 0059's are. `admin_end_access` makes an
account read-only now; the existing clean-up deletes it thirty days on
unless it is given time. `admin_extend_trial` moves a no-card trial's end,
and only that: an account that has paid, or was comped, is refused, so a
trial stays a trial. `admin_message` writes a From StudyBuddy line to one account
or to every living one; the web role still cannot (0053).

Revision ID: 0060
Revises: 0059
"""
from alembic import op

revision = "0060"
down_revision = "0059"

UP = """
CREATE TABLE admin_actions (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    at          timestamptz NOT NULL DEFAULT now(),
    admin_email text NOT NULL,
    action      text NOT NULL CHECK (action IN ('comp', 'trial', 'end', 'signout', 'delete', 'message', 'broadcast')),
    target      uuid,                      -- an account's id and no more: no foreign key, so it outlives the account
    detail      text NOT NULL DEFAULT ''
);
CREATE INDEX admin_actions_target ON admin_actions (target, at);
-- The default privileges hand every new table to the web role (0001). Not this one.
REVOKE ALL ON admin_actions FROM studybuddy_app;

CREATE FUNCTION admin_log(p_admin text, p_action text, p_target uuid, p_detail text) RETURNS void AS $$
    INSERT INTO public.admin_actions (admin_email, action, target, detail) VALUES (p_admin, p_action, p_target, p_detail)
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE FUNCTION admin_action_log(p_target uuid DEFAULT NULL)
RETURNS TABLE (at timestamptz, admin_email text, action text, target uuid, target_email text, detail text) AS $$
    SELECT a.at, a.admin_email, a.action, a.target, s.email, a.detail
      FROM public.admin_actions a LEFT JOIN public.students s ON s.id = a.target
     WHERE p_target IS NULL OR a.target = p_target
     ORDER BY a.at DESC LIMIT 200
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE FUNCTION admin_end_access(p_student uuid) RETURNS boolean AS $$
BEGIN
    UPDATE public.students SET state = 'expired', expires_on = CURRENT_DATE
     WHERE id = p_student AND state IN ('active', 'waitlist');
    IF NOT FOUND THEN RETURN false; END IF;
    -- The page says "your free trial ended on" the trial's own date: it ended today.
    UPDATE public.payments SET expires_on = CURRENT_DATE
     WHERE student_id = p_student AND product = 'trial' AND expires_on > CURRENT_DATE;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE FUNCTION admin_extend_trial(p_student uuid, p_until date) RETURNS boolean AS $$
BEGIN
    IF p_until <= CURRENT_DATE THEN RETURN false; END IF;
    PERFORM 1 FROM public.students WHERE id = p_student AND state <> 'deleted' FOR UPDATE;
    IF NOT FOUND THEN RETURN false; END IF;
    -- A no-card trial and nothing else: a payment or a comp has its own end date.
    IF EXISTS (SELECT 1 FROM public.payments WHERE student_id = p_student AND product <> 'trial') THEN RETURN false; END IF;
    UPDATE public.payments SET expires_on = p_until
     WHERE student_id = p_student AND product = 'trial' AND session_id LIKE 'week:%';
    IF NOT FOUND THEN RETURN false; END IF;
    UPDATE public.students SET state = 'active', expires_on = p_until WHERE id = p_student;
    RETURN true;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE FUNCTION admin_message(p_student uuid, p_body text) RETURNS integer AS $$
    WITH b AS (SELECT gen_random_uuid() AS id),      -- one batch, however many accounts
    sent AS (INSERT INTO public.messages (student_id, batch, body)
             SELECT s.id, b.id, p_body FROM public.students s, b
              WHERE s.state <> 'deleted' AND (p_student IS NULL OR s.id = p_student) RETURNING 1)
    SELECT count(*)::integer FROM sent
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION admin_log(text, text, uuid, text), admin_action_log(uuid), admin_end_access(uuid),
              admin_extend_trial(uuid, date), admin_message(uuid, text) FROM public;
GRANT EXECUTE ON FUNCTION admin_log(text, text, uuid, text), admin_action_log(uuid), admin_end_access(uuid),
              admin_extend_trial(uuid, date), admin_message(uuid, text) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_log(text, text, uuid, text), admin_action_log(uuid), admin_end_access(uuid), "
               "admin_extend_trial(uuid, date), admin_message(uuid, text); DROP TABLE admin_actions")
