"""A send the extension makes after today's run is read the same day (extension freshness spec v0.2 §0).

The extension's listing reached the student only through a run, and a run is
one a day ('now' and 'night' are unique per local date), so a second send
waited for tomorrow. Kind 'ingest' reads the latest listing into the
student's courses and grades and nothing else: no staging, no extraction, no
model. One row per student per local date, armed again by the next send once
it has finished (jobs.request_ingest), so a queued one is never doubled.

With two workers (fly scale, 2026-11-08) an ingest and a night for one student
could run at once, and the older replay finishing last would write over the
newer (Codex review of §0). claim_job now never claims a job for a student
whose other job holds a live lease. Claims take one transaction-scoped lock,
so two workers cannot both see that student free: the second's check runs
after the first's claim commits.

A claim of an ingest also records the listing ticket it starts from
(seen_ticket). Its finish arms it again when a newer listing landed while it
ran (jobs.finish); a worker that died on the last attempt never finishes, so
the lease-lapse path here does the same instead of failing it (Codex pass 3).
Tickets are read as numeric and only when they are JSON numbers: claim_job runs
for every student, so no one listing's value may abort it (security review).

Revision ID: 0168
Revises: 0167
"""
from alembic import op

revision = "0168"
down_revision = "0167"

CLAIM = """
CREATE OR REPLACE FUNCTION claim_job(p_worker text, p_lease interval)
RETURNS TABLE (id uuid, student_id uuid, kind text, due_on date, attempts integer) AS $$
DECLARE
    lapsed uuid[];
BEGIN
    PERFORM pg_advisory_xact_lock(hashtext('claim_job'));
    -- A lapsed last attempt fails; then an ingest among those is armed again when a newer listing landed after
    -- its claim. Lock first, read second, as jobs.finish does (Codex passes 4 and 5): the first statement locks
    -- the rows, and the second, a fresh snapshot under READ COMMITTED, sees any send committed before it; a
    -- send committed after waits on those locks in request_ingest and arms the row it then finds failed.
    WITH f AS (
        UPDATE public.jobs SET status = 'failed', lease_until = NULL, updated_at = now(),
                               last_error = COALESCE(last_error, 'the lease lapsed on the last attempt')
        WHERE status = 'running' AND lease_until < now() AND jobs.attempts >= max_attempts
        RETURNING jobs.id)
    SELECT array_agg(f.id) INTO lapsed FROM f;
    UPDATE public.jobs SET status = 'queued', attempts = 0, not_before = now(), lease_until = NULL, worker = NULL,
                           last_error = NULL, created_at = now(), updated_at = now()
    WHERE jobs.id = ANY(lapsed) AND jobs.kind = 'ingest' AND EXISTS (
        SELECT 1 FROM public.canvas_snapshots s WHERE s.student_id = jobs.student_id
        AND s.endpoint = 'extension_sync' AND jsonb_typeof(s.payload->'ticket') = 'number'
        AND (s.payload->>'ticket')::numeric > jobs.seen_ticket);
    RETURN QUERY
    UPDATE public.jobs j SET status = 'running', lease_until = now() + p_lease, worker = p_worker,
                             attempts = j.attempts + 1, updated_at = now(),
                             seen_ticket = CASE WHEN j.kind = 'ingest' THEN (
                                 SELECT (s.payload->>'ticket')::numeric FROM public.canvas_snapshots s
                                 WHERE s.student_id = j.student_id AND s.endpoint = 'extension_sync'
                                 AND jsonb_typeof(s.payload->'ticket') = 'number') END
    WHERE j.id = (SELECT c.id FROM public.jobs c
                  WHERE ((c.status = 'queued' AND c.not_before <= now())
                         OR (c.status = 'running' AND c.lease_until < now()))
                    AND NOT EXISTS (SELECT 1 FROM public.jobs o WHERE o.student_id = c.student_id
                                    AND o.id <> c.id AND o.status = 'running' AND o.lease_until >= now())
                  ORDER BY c.due_on, c.not_before, c.created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING j.id, j.student_id, j.kind, j.due_on, j.attempts;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""

# 0026's claim_job, as it was.
OLD_CLAIM = """
CREATE OR REPLACE FUNCTION claim_job(p_worker text, p_lease interval)
RETURNS TABLE (id uuid, student_id uuid, kind text, due_on date, attempts integer) AS $$
BEGIN
    UPDATE public.jobs SET status = 'failed', lease_until = NULL, updated_at = now(),
                           last_error = COALESCE(last_error, 'the lease lapsed on the last attempt')
    WHERE status = 'running' AND lease_until < now() AND jobs.attempts >= max_attempts;
    RETURN QUERY
    UPDATE public.jobs j SET status = 'running', lease_until = now() + p_lease, worker = p_worker,
                             attempts = j.attempts + 1, updated_at = now()
    WHERE j.id = (SELECT c.id FROM public.jobs c
                  WHERE (c.status = 'queued' AND c.not_before <= now())
                     OR (c.status = 'running' AND c.lease_until < now())
                  ORDER BY c.due_on, c.not_before, c.created_at LIMIT 1 FOR UPDATE SKIP LOCKED)
    RETURNING j.id, j.student_id, j.kind, j.due_on, j.attempts;
END $$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
"""


def upgrade() -> None:
    op.execute("ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check")
    op.execute("ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('night', 'now', 'ingest'))")
    # An ingest's: the listing it started from. numeric, as the casts are: no stored ticket can make one throw.
    op.execute("ALTER TABLE jobs ADD COLUMN seen_ticket numeric")
    op.execute(CLAIM)


def downgrade() -> None:
    op.execute(OLD_CLAIM)
    op.execute("ALTER TABLE jobs DROP COLUMN seen_ticket")
    op.execute("DELETE FROM jobs WHERE kind = 'ingest'")
    op.execute("ALTER TABLE jobs DROP CONSTRAINT jobs_kind_check")
    op.execute("ALTER TABLE jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('night', 'now'))")
