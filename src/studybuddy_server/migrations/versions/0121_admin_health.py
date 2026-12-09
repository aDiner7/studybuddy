"""Each account's health, for the admin's Health page and the health loop (plan 2026-10-06).

`admin_health` is one row per living account: its milestones, its agent's
connector, what waits in its queue by kind, when its agent last worked and
last reported a run, its refusals of the last day counted by tool, and its
last night. Counts, times and tool names only; never an email, a refusal's
words, a title, a brief or the work. The billing role's, as
`admin_accounts` is (0059), so the web role cannot execute it.

Revision ID: 0121
Revises: 0120
"""
from alembic import op

revision = "0121"
down_revision = "0120"

UP = """
CREATE FUNCTION admin_health(p_now timestamptz DEFAULT now())
RETURNS TABLE (id uuid, state text, created_at timestamptz, milestones text[],
               agents integer, agent_used timestamptz, careers_on boolean, queue jsonb,
               last_work timestamptz, last_report timestamptz, refusals jsonb,
               run_status text, run_step text, run_error text, run_finished_at timestamptz) AS $$
    SELECT s.id, s.state, s.created_at,
           ARRAY(SELECT m.name FROM public.milestones m WHERE m.student_id = s.id ORDER BY m.at),
           (SELECT count(DISTINCT t.family)::integer FROM public.connector_tokens t
             WHERE t.student_id = s.id AND NOT t.revoked AND t.expires_at > p_now),
           (SELECT max(t.last_used) FROM public.connector_tokens t WHERE t.student_id = s.id),
           coalesce((SELECT p.careers_on FROM public.preferences p WHERE p.student_id = s.id), false),
           coalesce((SELECT jsonb_agg(jsonb_build_object('kind', q.kind, 'status', q.status, 'n', q.n,
                                                         'oldest', q.oldest, 'idle', q.idle, 'claim_until', q.claim_until))
                       -- What list_work offers (an unticked class gets only its syllabus, 0100; a hidden one nothing), aged from when
                       -- it last went on the queue (a restage stamps queued_at, 0057). `idle` is the oldest no
                       -- live claim holds, as admin_accounts counts it (0105) (Codex, 2026-10-12).
                       FROM (SELECT i.kind, i.status, count(*) AS n, min(coalesce(i.queued_at, i.created_at)) AS oldest,
                                    min(coalesce(i.queued_at, i.created_at)) FILTER (
                                        WHERE i.status = 'queued' OR i.claimed_until IS NULL OR i.claimed_until < p_now) AS idle,
                                    min(i.claimed_until) AS claim_until
                               FROM public.work_items i
                               LEFT JOIN public.enrolments e ON e.course_id = i.course_id AND e.student_id = s.id
                              WHERE i.student_id = s.id AND i.status IN ('queued', 'claimed')
                                AND (i.kind = 'syllabus' OR e.finn_on IS NOT FALSE) AND e.dropped IS NOT TRUE
                              GROUP BY 1, 2) q), '[]'::jsonb),
           -- The agent at work on the queue: list_work, get_item and every submit a run makes. A dashboard
           -- drawn in the student's artifact is not a run, and a shared lecture, a prior GPA or a
           -- timetable is submitted with no run around it (Codex, 2026-10-06).
           (SELECT max(a.at) FROM public.agent_calls a WHERE a.student_id = s.id AND a.at <= p_now
             AND (a.tool IN ('list_work', 'get_item') OR (a.tool LIKE 'submit\\_%'
                  AND a.tool NOT IN ('submit_handed_notes', 'submit_prior_gpa', 'submit_timetable')))),
           (SELECT max(a.at) FROM public.agent_calls a WHERE a.student_id = s.id AND a.at <= p_now
             AND a.tool = 'report_run' AND a.ok),
           -- Refusals by tool, counted: never the text, which can quote the agent's own words, such as a
           -- policy sentence it says the syllabus holds (Codex P1, 2026-10-06).
           coalesce((SELECT jsonb_object_agg(f.tool, f.n)
                       FROM (SELECT a.tool, count(*) AS n FROM public.agent_calls a
                              WHERE a.student_id = s.id AND NOT a.ok
                                AND a.at > p_now - interval '24 hours' AND a.at <= p_now
                              GROUP BY 1) f), '{}'::jsonb),
           -- The exception's class, never its message, as admin_accounts reads it.
           r.status, r.failed_step, coalesce(substring(r.error from '^[A-Za-z_][A-Za-z0-9_.]{0,39}(?=:)'), ''),
           r.finished_at
    FROM public.students s
    LEFT JOIN LATERAL (SELECT n.status, n.failed_step, n.error, n.finished_at FROM public.runs n
                        WHERE n.student_id = s.id AND n.kind = 'nightly' ORDER BY n.started_at DESC LIMIT 1) r ON true
    WHERE s.state IN ('active', 'waitlist')
    ORDER BY s.created_at DESC
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION admin_health(timestamptz) FROM public;
GRANT EXECUTE ON FUNCTION admin_health(timestamptz) TO studybuddy_billing;
"""


def upgrade() -> None:
    op.execute(UP)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_health(timestamptz)")
