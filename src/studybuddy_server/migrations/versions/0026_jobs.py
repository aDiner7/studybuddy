"""The night is a job, not an alarm clock (decision 2026-09-13).

One row per student per campus date, claimed through a door with SKIP
LOCKED under a lease, retried three times, and picked up again after a
worker restart at any hour: Codex's architecture review (2026-09-10)
named the clock-driven sequential run as the first thing to break.

Revision ID: 0026
Revises: 0025
"""
from alembic import op

revision = "0026"
down_revision = "0025"

SQL = """
CREATE TABLE jobs (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    student_id   uuid NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind         text NOT NULL CHECK (kind IN ('night')),
    due_on       date NOT NULL,                       -- the campus date whose night this is
    status       text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed')),
    attempts     integer NOT NULL DEFAULT 0,
    max_attempts integer NOT NULL DEFAULT 3,
    not_before   timestamptz NOT NULL DEFAULT now(),  -- a retry waits here
    lease_until  timestamptz,                         -- a running job past this is claimable again
    worker       text,
    run_id       uuid REFERENCES runs(id) ON DELETE SET NULL,
    last_error   text,
    created_at   timestamptz NOT NULL DEFAULT now(),
    updated_at   timestamptz NOT NULL DEFAULT now(),
    UNIQUE (student_id, kind, due_on)
);
CREATE INDEX jobs_open ON jobs (not_before) WHERE status IN ('queued', 'running');
SELECT private_table('jobs');

-- Tonight's job for every linked student, once: a rerun adds nothing.
CREATE OR REPLACE FUNCTION enqueue_nights(p_due date) RETURNS integer AS $$
    WITH ins AS (
        INSERT INTO public.jobs (student_id, kind, due_on)
        SELECT id, 'night', p_due FROM public.linked_students() AS id
        ON CONFLICT (student_id, kind, due_on) DO NOTHING RETURNING 1)
    SELECT count(*)::integer FROM ins
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

-- The oldest job that is due and free, leased to this worker. A job whose
-- lease ran out is free again: its worker died. One that died on its last
-- attempt is failed here, never run a fourth time (Codex pass W). SKIP
-- LOCKED keeps two workers from taking the same row.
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

-- Done, or back in the queue after a wait, or failed for good after the
-- last attempt. Only the leaseholder may finish its job.
CREATE OR REPLACE FUNCTION finish_job(p_id uuid, p_worker text, p_ok boolean, p_error text,
                                      p_run uuid, p_retry interval) RETURNS text AS $$
    UPDATE public.jobs SET
        status = CASE WHEN p_ok THEN 'done' WHEN attempts >= max_attempts THEN 'failed' ELSE 'queued' END,
        not_before = CASE WHEN p_ok OR attempts >= max_attempts THEN not_before ELSE now() + p_retry END,
        lease_until = NULL, last_error = p_error, run_id = COALESCE(p_run, run_id), updated_at = now()
    WHERE id = p_id AND status = 'running' AND worker = p_worker
    RETURNING status
$$ LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp;

-- For the 07:00 check: how long the oldest due job has been waiting.
CREATE OR REPLACE FUNCTION oldest_open_job_age() RETURNS interval AS $$
    SELECT max(now() - created_at) FROM public.jobs
    WHERE (status = 'queued' AND not_before <= now()) OR (status = 'running' AND lease_until < now())
$$ LANGUAGE sql SECURITY DEFINER STABLE SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION enqueue_nights(date) FROM public;
REVOKE ALL ON FUNCTION claim_job(text, interval) FROM public;
REVOKE ALL ON FUNCTION finish_job(uuid, text, boolean, text, uuid, interval) FROM public;
REVOKE ALL ON FUNCTION oldest_open_job_age() FROM public;
GRANT EXECUTE ON FUNCTION enqueue_nights(date) TO studybuddy_app;
GRANT EXECUTE ON FUNCTION claim_job(text, interval) TO studybuddy_app;
GRANT EXECUTE ON FUNCTION finish_job(uuid, text, boolean, text, uuid, interval) TO studybuddy_app;
GRANT EXECUTE ON FUNCTION oldest_open_job_age() TO studybuddy_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    op.execute("DROP FUNCTION IF EXISTS oldest_open_job_age(); DROP FUNCTION IF EXISTS finish_job(uuid, text, boolean, text, uuid, interval); "
               "DROP FUNCTION IF EXISTS claim_job(text, interval); DROP FUNCTION IF EXISTS enqueue_nights(date); DROP TABLE jobs")
