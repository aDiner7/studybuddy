"""The admin dashboard's two doors (decision 2026-09-30, look only).

`admin_accounts` is one row per account: who, the plan, what Canvas, Google,
the night and the agent last did, and counts of what StudyBuddy holds. Never a
title, a brief, a note, a card or an error's message: the privacy page says
the operator sees whether the night ran and counts of what was staged, and
reads coursework only with consent. `admin_timeline` is one account's
payments, nights, milestones, rewards, what the student sent through the
form, and the script errors their page reported.

Both are the billing role's, as `owed_referrals` is (0054): the web role
cannot execute them, so a bug in a student's page cannot list accounts.

Revision ID: 0059
Revises: 0058
"""
from alembic import op

revision = "0059"
down_revision = "0058"

UP = """
CREATE FUNCTION admin_accounts(p_id uuid DEFAULT NULL)
RETURNS TABLE (id uuid, email text, name text, state text, expires_on date, created_at timestamptz,
               canvas_linked boolean, canvas_expires_on date, google_status text,
               plan text, paid_n integer, paid_cents integer, last_paid_at timestamptz,
               run_status text, run_step text, run_error text, run_finished_at timestamptz,
               agents integer, agent_client text, agent_used timestamptz,
               waiting integer, parked integer, notes integer, drafts integer, exams integer, cards integer,
               last_signin timestamptz, referred_by text, friends integer, feedback_n integer, errors_7d integer,
               milestones text[]) AS $$
    SELECT s.id, s.email, s.name, s.state, s.expires_on, s.created_at,
           sec.canvas_token IS NOT NULL, sec.canvas_expires_on, sec.google_status,
           (SELECT p.product FROM public.payments p WHERE p.student_id = s.id ORDER BY p.paid_at DESC, p.id DESC LIMIT 1),
           (SELECT count(*)::integer FROM public.payments p
             WHERE p.student_id = s.id AND p.amount_cents > 0 AND p.product IN ('first_month', 'renewal')),
           (SELECT coalesce(sum(p.amount_cents), 0)::integer FROM public.payments p WHERE p.student_id = s.id),
           (SELECT max(p.paid_at) FROM public.payments p WHERE p.student_id = s.id AND p.amount_cents > 0),
           -- The exception's class, never its message: a message can quote the work. A name
           -- before a colon is a class; an error with no such name shows nothing.
           r.status, r.failed_step, coalesce(substring(r.error from '^[A-Za-z_][A-Za-z0-9_.]{0,39}(?=:)'), ''), r.finished_at,
           (SELECT count(DISTINCT t.family)::integer FROM public.connector_tokens t
             WHERE t.student_id = s.id AND NOT t.revoked AND t.expires_at > now()),
           (SELECT c.client_name FROM public.connector_tokens t JOIN public.oauth_clients c ON c.client_id = t.client_id
             WHERE t.student_id = s.id ORDER BY t.last_used DESC NULLS LAST, t.created_at DESC LIMIT 1),
           (SELECT max(t.last_used) FROM public.connector_tokens t WHERE t.student_id = s.id),
           w.waiting, w.parked, w.notes, w.drafts, w.exams,
           (SELECT count(*)::integer FROM public.cards k WHERE k.student_id = s.id AND NOT k.retired),
           (SELECT max(x.created_at) FROM public.sessions x WHERE x.student_id = s.id),
           (SELECT b.email FROM public.students b WHERE b.id = s.referred_by),
           (SELECT count(*)::integer FROM public.students f WHERE f.referred_by = s.id),
           (SELECT count(*)::integer FROM public.feedback fb WHERE fb.student_id = s.id),
           (SELECT count(*)::integer FROM public.client_errors e WHERE e.student_id = s.id AND e.at > now() - interval '7 days'),
           ARRAY(SELECT m.name FROM public.milestones m WHERE m.student_id = s.id ORDER BY m.at)
    FROM public.students s
    LEFT JOIN public.student_secrets sec ON sec.student_id = s.id
    LEFT JOIN LATERAL (SELECT n.status, n.failed_step, n.error, n.finished_at FROM public.runs n
                        WHERE n.student_id = s.id AND n.kind = 'nightly' ORDER BY n.started_at DESC LIMIT 1) r ON true
    LEFT JOIN LATERAL (SELECT count(*) FILTER (WHERE i.status IN ('queued', 'claimed'))::integer AS waiting,
                              count(*) FILTER (WHERE i.status = 'needs_you')::integer AS parked,
                              count(*) FILTER (WHERE i.status = 'done' AND i.kind = 'notes')::integer AS notes,
                              count(*) FILTER (WHERE i.status = 'done' AND i.kind = 'homework')::integer AS drafts,
                              count(*) FILTER (WHERE i.status = 'done' AND i.kind = 'mock_exam')::integer AS exams
                         FROM public.work_items i WHERE i.student_id = s.id) w ON true
    WHERE s.state <> 'deleted' AND (p_id IS NULL OR s.id = p_id)
    ORDER BY s.created_at DESC, s.email
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

CREATE FUNCTION admin_timeline(p_id uuid)
RETURNS TABLE (at timestamptz, kind text, what text) AS $$
    SELECT * FROM (
        SELECT p.paid_at, 'payment', p.product || ' $' || (p.amount_cents / 100) || ', until ' || p.expires_on
          FROM public.payments p WHERE p.student_id = p_id
        UNION ALL
        (SELECT coalesce(n.finished_at, n.started_at), 'night',
                n.status || coalesce(' at ' || n.failed_step, '')
                || coalesce(' (' || substring(n.error from '^[A-Za-z_][A-Za-z0-9_.]{0,39}(?=:)') || ')', '')
           FROM public.runs n WHERE n.student_id = p_id AND n.kind = 'nightly' ORDER BY n.started_at DESC LIMIT 14)
        UNION ALL
        SELECT m.at, 'milestone', m.name FROM public.milestones m WHERE m.student_id = p_id
        UNION ALL
        SELECT r.created_at, 'reward', CASE WHEN r.kind = 'month' THEN 'a free month' ELSE '$' || (r.amount_cents / 100) END
               || ' ' || r.status || ', a friend''s payment ' || r.stage
          FROM public.referrals r WHERE r.student_id = p_id
        UNION ALL
        -- What the student sent through the form, as written: the privacy page says the operator reads it.
        SELECT f.at, 'feedback', CASE WHEN f.verdict <> '' THEN f.verdict || ': ' ELSE '' END || f.body
          FROM public.feedback f WHERE f.student_id = p_id
        UNION ALL
        (SELECT e.at, 'page error', e.message || CASE WHEN e.tab <> '' THEN ' (' || e.tab || ')' ELSE '' END
           FROM public.client_errors e WHERE e.student_id = p_id ORDER BY e.at DESC LIMIT 14)
    ) t(at, kind, what) ORDER BY 1 DESC
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION admin_accounts(uuid), admin_timeline(uuid) FROM public;
GRANT EXECUTE ON FUNCTION admin_accounts(uuid), admin_timeline(uuid) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_accounts(uuid), admin_timeline(uuid)")
