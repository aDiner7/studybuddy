"""The admin list counts work an active agent leaves (2026-10-11).

Every call to /mcp stamps the token's last_used, so a chat opening or the
dashboard drawing kept an account green on /admin while its queue sat: the
page asked only whether the agent had been quiet for a day and a half. The
07:00 alert already asks the better question (alert.agent_lines, 2026-10-05);
`admin_accounts` now counts the same two things, items over three days old
that no live claim holds and claims six hours dead, and the kinds they are.
Counts and kind names only, like the rest of the row.

Revision ID: 0120
Revises: 0119
"""
import importlib

from alembic import op

# careers.KINDS as it stands: a migration keeps the list it was written with.
CAREERS_KINDS = ("'resume_critique', 'tailored_resume', 'application_answers', 'resume_rewrite', 'job_fit', 'find_posting', "
                 "'interview_prep', 'offer_review'")

revision = "0120"
down_revision = "0119"

GRANT = """
REVOKE ALL ON FUNCTION admin_accounts(uuid) FROM public;
GRANT EXECUTE ON FUNCTION admin_accounts(uuid) TO studybuddy_billing;
"""
NEW = """
CREATE FUNCTION admin_accounts(p_id uuid DEFAULT NULL)
RETURNS TABLE (id uuid, email text, name text, state text, expires_on date, created_at timestamptz,
               canvas_linked boolean, canvas_expires_on date, google_status text,
               plan text, paid_n integer, paid_cents integer, last_paid_at timestamptz,
               run_status text, run_step text, run_error text, run_finished_at timestamptz,
               agents integer, agent_client text, agent_used timestamptz,
               waiting integer, parked integer, stalled integer, abandoned integer, left_kinds text, notes integer, drafts integer, exams integer, cards integer,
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
           w.waiting, w.parked, l.stalled, l.abandoned, l.left_kinds, w.notes, w.drafts, w.exams,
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
    -- What an agent that calls StudyBuddy still leaves, by the 07:00 alert's rule (alert.agent_lines):
    -- over three days since it last went on the queue and not under a live claim, or a claim six hours dead. Careers
    -- items count only while Careers is on, since list_work offers them only then.
    LEFT JOIN LATERAL (SELECT count(*) FILTER (WHERE coalesce(i.queued_at, i.created_at) < now() - interval '72 hours'
                                                 AND NOT (i.status = 'claimed' AND i.claimed_until >= now()))::integer AS stalled,
                              count(*) FILTER (WHERE i.status = 'claimed'
                                                 AND i.claimed_until < now() - interval '6 hours')::integer AS abandoned,
                              string_agg(DISTINCT i.kind, ', ' ORDER BY i.kind) FILTER (
                                  WHERE (coalesce(i.queued_at, i.created_at) < now() - interval '72 hours'
                                         AND NOT (i.status = 'claimed' AND i.claimed_until >= now()))
                                     OR (i.status = 'claimed' AND i.claimed_until < now() - interval '6 hours')) AS left_kinds
                         FROM public.work_items i
                         LEFT JOIN public.enrolments e ON e.course_id = i.course_id AND e.student_id = s.id
                        WHERE i.student_id = s.id AND i.status IN ('queued', 'claimed')
                          -- list_work's rules: an unticked class offers only its syllabus, a hidden one nothing.
                          AND (i.kind = 'syllabus' OR e.finn_on IS NOT FALSE) AND e.dropped IS NOT TRUE
                          AND (i.kind NOT IN (CAREERS_KINDS) OR coalesce((SELECT p.careers_on FROM public.preferences p
                                                                          WHERE p.student_id = s.id), false))) l ON true
    WHERE s.state <> 'deleted' AND (p_id IS NULL OR s.id = p_id)
    ORDER BY s.created_at DESC, s.email
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute("DROP FUNCTION admin_accounts(uuid)")
    op.execute(NEW.replace("CAREERS_KINDS", CAREERS_KINDS) + GRANT)


def downgrade() -> None:
    op.execute("DROP FUNCTION admin_accounts(uuid)")
    op.execute(importlib.import_module("studybuddy_server.migrations.versions.0059_admin_accounts").UP.split("CREATE FUNCTION admin_timeline")[0] + GRANT)
