"""The night as a job table (decision 2026-09-13).

Every linked student gets one `night` job per campus date. A worker
enqueues, claims the oldest due job under a lease, runs that student's
night, and records the outcome; a failure waits and retries up to three
times; a restart at any hour picks up whatever is queued or whose lease
ran out. The clock remains only for enqueueing (the night's date), the
backup and the 07:00 check.
"""
from __future__ import annotations

import logging
import os
import socket
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Callable
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from studybuddy_server import funnel, milestones

CAMPUS = ZoneInfo("America/New_York")
NIGHT_HOUR = 1                      # the night for date D is due from 01:00 on D
# StudyBuddy's own run hour when the student has chosen none: the column default
# from 0042, the agent's hour being the one after (mcp.agent_hour). Every
# account has a preferences row from sign-up (0078), so this is the value a
# row-less legacy account is given (ensure_default_schedule) and the hour the
# night-not-scheduled email's one-click link sets (schedule_default).
DEFAULT_NIGHT_HOUR = 2
LEASE = timedelta(hours=2)
RETRY = timedelta(minutes=15)
STUCK_AFTER = timedelta(hours=2)   # a run row open this long is a worker that died mid-night (G7)
log = logging.getLogger(__name__)


@dataclass
class Job:
    id: uuid.UUID
    student_id: uuid.UUID
    kind: str
    due_on: date
    attempts: int


def due_on(now: datetime, tz: ZoneInfo = CAMPUS) -> date:
    """The campus bookkeeping date at `now`: today from 01:00, yesterday
    before it. The expiry pass and the heartbeat run once per such date;
    the nights themselves are queued by each student's own clock
    (`enqueue_nights`, decision 2026-09-17)."""
    return (now.astimezone(tz) - timedelta(hours=NIGHT_HOUR)).date()


@dataclass(frozen=True)
class RunPrefs:
    tz: str      # an IANA zone: the student's choice, else the university's
    hour: int    # 0-23, the hour StudyBuddy's night runs
    days: str    # seven '0'/'1' flags, Monday first


def run_prefs(engine: Engine, student_id: uuid.UUID) -> RunPrefs:
    """When this student's night runs (Settings, decision 2026-09-17), with
    the university's zone and 02:00 every day standing in for anything unset."""
    from studybuddy_server.db import student_scope
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT COALESCE(p.run_tz, u.timezone, 'America/New_York'), COALESCE(p.run_hour, 2), "
            "COALESCE(p.run_days, '1111111') FROM students s "
            "LEFT JOIN universities u ON u.id = s.university_id "
            "LEFT JOIN preferences p ON p.student_id = s.id WHERE s.id = :s"), {"s": student_id}).one()
    try:
        ZoneInfo(row[0])
    except (KeyError, ValueError):
        return RunPrefs(tz="America/New_York", hour=int(row[1]), days=row[2])
    return RunPrefs(tz=row[0], hour=int(row[1]), days=row[2])


def worker_name() -> str:
    return os.environ.get("FLY_MACHINE_ID") or f"{socket.gethostname()}:{os.getpid()}"


def enqueue_nights(engine: Engine, now: datetime | None = None) -> int:
    """Queue the night of every linked student whose own clock has passed
    their hour on a day they chose (decision 2026-09-17); once per student
    and local date, so a call every turn of the loop adds nothing twice."""
    with engine.begin() as c:
        return c.execute(text("SELECT enqueue_nights(:t)"), {"t": now or datetime.now(tz=CAMPUS)}).scalar_one()


def request_now(engine: Engine, student_id: uuid.UUID, now: datetime | None = None) -> bool:
    """Queue a run the student asked for, and say whether this call queued
    it. One per student per local date (their own zone, decision 2026-09-17):
    a second press today, or the paste of a second token, lands on the same
    row and changes nothing. The worker claims it within a minute, so the
    first ingest happens while the student is still on the setup page
    instead of at their hour (trial, 2026-09-15)."""
    from studybuddy_server.db import student_scope
    day = (now or datetime.now(tz=CAMPUS)).astimezone(ZoneInfo(run_prefs(engine, student_id).tz)).date()
    with student_scope(engine, student_id) as c:
        return c.execute(text(
            # Only a student whose Canvas token is stored: a run without one
            # fails three times and tells the student nothing (Codex's rule
            # that a queue must not hold work that cannot succeed), or one
            # whose Canvas extension has sent a listing (decision 2026-10-12).
            "INSERT INTO jobs (student_id, kind, due_on) SELECT :s, 'now', :d "
            "WHERE EXISTS (SELECT 1 FROM student_secrets WHERE student_id = :s AND canvas_token IS NOT NULL) "
            "OR EXISTS (SELECT 1 FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'extension_sync') "
            "ON CONFLICT (student_id, kind, due_on) DO NOTHING RETURNING id"),
            {"s": student_id, "d": day}).first() is not None


# An ingest row armed again as if queued now (the 07:00 check ages a job by created_at).
_REARM = ("status = 'queued', attempts = 0, not_before = now(), lease_until = NULL, worker = NULL, "
          "last_error = NULL, created_at = now(), updated_at = now()")


def request_ingest(engine: Engine, student_id: uuid.UUID, now: datetime | None = None) -> bool:
    """Queue a read of the extension's latest listing into the student's
    courses and grades, and say whether this call queued it (extension
    freshness spec v0.2 §0). Asked after today's run already exists, so a
    send later in the day is seen the same day. Today's one row is armed
    again once it has finished; one still queued is left alone, since it
    reads whatever listing is latest when it starts. One running may have
    read an older listing: its own finish arms it again when a newer one
    landed meanwhile (`finish`, `again_after`). Only for a student the
    extension reads (extension.uses_extension): a token student's night
    reads Canvas itself."""
    from studybuddy_server.db import student_scope
    day = (now or datetime.now(tz=CAMPUS)).astimezone(ZoneInfo(run_prefs(engine, student_id).tz)).date()
    with student_scope(engine, student_id) as c:
        return c.execute(text(
            "INSERT INTO jobs (student_id, kind, due_on) SELECT :s, 'ingest', :d "
            "WHERE EXISTS (SELECT 1 FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'extension_sync') "
            "AND NOT EXISTS (SELECT 1 FROM student_secrets WHERE student_id = :s AND canvas_token IS NOT NULL) "
            f"ON CONFLICT (student_id, kind, due_on) DO UPDATE SET {_REARM} "
            "WHERE jobs.status IN ('done', 'failed') RETURNING id"),
            {"s": student_id, "d": day}).first() is not None


def _listing_ticket(engine: Engine, student_id: uuid.UUID) -> Decimal | None:
    """The ticket of the extension listing on file, which an ingest about to start will read or pass."""
    from studybuddy_server.db import student_scope
    with student_scope(engine, student_id) as c:
        return c.execute(text("SELECT (payload->>'ticket')::numeric FROM canvas_snapshots "
                              "WHERE student_id = :s AND endpoint = 'extension_sync' "
                              "AND jsonb_typeof(payload->'ticket') = 'number'"), {"s": student_id}).scalar()


def ensure_default_schedule(engine: Engine, student_id: uuid.UUID,
                            hour: int = DEFAULT_NIGHT_HOUR) -> None:
    """Give a set-up account a nightly hour if it has no preferences row at
    all (G2 activation, 2026-10-22). Every account made since 0078 gets its
    row at sign-up, so this is the safety net for a legacy account: it inserts
    a row at the default hour and leaves any row that exists untouched, so an
    hour the student chose in Settings is never overridden. So no one who
    finished setup stays without a nightly schedule."""
    from studybuddy_server.db import student_scope
    with student_scope(engine, student_id) as c:
        c.execute(text("INSERT INTO preferences (student_id, run_hour) VALUES (:s, :h) "
                       "ON CONFLICT (student_id) DO NOTHING"), {"s": student_id, "h": hour})


def schedule_default(engine: Engine, student_id: uuid.UUID,
                     hour: int = DEFAULT_NIGHT_HOUR) -> bool:
    """The night-not-scheduled email's one-click action (G2 activation): set
    the nightly run to the default hour, every day, once. True the first time,
    so the route can queue a run and say what changed; False on a repeat, which
    changes nothing (the link is single-use, recorded in email_actions). The
    student clicked a link that names the hour, so setting it is their consent,
    not an override of a Settings choice."""
    from studybuddy_server.db import student_scope
    with student_scope(engine, student_id) as c:
        first = c.execute(text(
            "INSERT INTO email_actions (student_id, kind) VALUES (:s, 'night_schedule') "
            "ON CONFLICT (student_id, kind) DO NOTHING RETURNING at"), {"s": student_id}).first()
        if first is not None:
            c.execute(text("UPDATE preferences SET run_hour = :h, run_days = '1111111', updated_at = now() "
                           "WHERE student_id = :s"), {"s": student_id, "h": hour})
    return first is not None


def latest_run_job(engine: Engine, student_id: uuid.UUID) -> dict | None:
    """The student's most recent job and, when it has one, the run it wrote:
    what the setup page reports while the first ingest is under way. Never
    an extension ingest: it stages nothing, so it must not stand in for a
    run that failed."""
    from studybuddy_server.db import student_scope
    with student_scope(engine, student_id) as c:
        row = c.execute(text(
            "SELECT j.kind, j.status, j.attempts, j.max_attempts, j.last_error, j.created_at, "
            "r.finished_at, r.status AS run_status FROM jobs j "
            "LEFT JOIN runs r ON r.id = j.run_id WHERE j.student_id = :s AND j.kind <> 'ingest' "
            "ORDER BY j.created_at DESC LIMIT 1"), {"s": student_id}).mappings().first()
    return dict(row) if row else None


def claim(engine: Engine, worker: str, lease: timedelta = LEASE) -> Job | None:
    with engine.begin() as c:
        row = c.execute(text("SELECT * FROM claim_job(:w, :l)"), {"w": worker, "l": lease}).first()
    return Job(row.id, row.student_id, row.kind, row.due_on, row.attempts) if row else None


def finish(engine: Engine, job: Job, worker: str, ok: bool, error: str | None = None,
           run_id: uuid.UUID | None = None, retry: timedelta = RETRY,
           again_after: Decimal | None = None) -> str | None:
    """'done', 'queued' (a retry waits) or 'failed'; None when this worker
    no longer held the job (its lease had lapsed and another took it).

    `again_after` is an ingest's: the listing ticket on file when it began.
    A send that landed while it ran found it running and queued nothing, so
    a finished ingest, done or failed for good, is armed again in the same
    transaction when a newer listing is on file: no crash between the two
    can lose that send (Codex review of §0, pass 2)."""
    from studybuddy_server.db import student_scope
    with (student_scope(engine, job.student_id) if again_after is not None else engine.begin()) as c:
        status = c.execute(text("SELECT finish_job(:i, :w, :ok, :e, :r, :retry)"),
                           {"i": job.id, "w": worker, "ok": ok, "e": (error or "")[:2000] or None,
                            "r": run_id, "retry": retry}).scalar()
        if again_after is not None and status in ("done", "failed") and c.execute(text(
                f"UPDATE jobs SET {_REARM} WHERE id = :i AND status IN ('done', 'failed') AND EXISTS ("
                "SELECT 1 FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'extension_sync' "
                "AND jsonb_typeof(payload->'ticket') = 'number' AND (payload->>'ticket')::numeric > :t) RETURNING id"),
                {"i": job.id, "s": job.student_id, "t": again_after}).first():
            log.info("job %s: a newer listing landed while it ran; armed again", job.id)
        return status


def oldest_open_age(engine: Engine) -> timedelta | None:
    with engine.connect() as c:
        return c.execute(text("SELECT oldest_open_job_age()")).scalar()


def reap_stuck_runs(engine: Engine, timeout: timedelta = STUCK_AFTER,
                    now: datetime | None = None) -> tuple[int, int]:
    """Close run rows that never finished and, where it is safe, queue one
    retry. A worker that dies mid-night leaves its `runs` row at 'running'
    forever (G7, live: 9 such rows against 263 clean), and a NUL byte that
    the close itself could not write left the same scar; the 07:00 check then
    reads it as a night still in progress. The job queue reclaims a lapsed
    lease on its own, so here the run row is the thing to settle.

    A run open past `timeout` (default 2h, one lease; a run that honestly ran
    longer would have had its job's lease reclaimed and opened a fresh row) is
    marked failed with a reason. It is reaped once, because 'running' becomes
    'failed' and the next sweep no longer sees it, so the retry below fires at
    most once per stuck run.

    'Safe' to retry means the student is live with a way in (a stored Canvas
    token, or an extension listing) and the night is genuinely abandoned:

    - No job that will still run. A queued job, or a running one the queue will
      reclaim (its lease live, or lapsed with an attempt left), is about to run
      the night, so a second job would double the work. A running job whose
      lease lapsed on its *last* attempt is dead — claim_job fails it, never
      runs it a fourth time — so it does not block the one recovery (G7 finding
      1: without this the exhausted job's momentary 'running' hid the night
      from recovery for good).
    - No later nightly run already succeeded. Each claim opens its own run row,
      so a crash on attempt one leaves a 'running' row while attempt two
      completes in a fresh row; re-queuing on the sight of the dead row alone
      would run a good night twice (G7 finding 3). A nightly run that finished
      ok/partial at or after the stuck one's start means the night is already
      done. Only 'nightly' rows count — a 'now' job opens one too, but a
      'connector' run is the student's own agent reporting its work and never
      did the night's ingest, so it must not pass as the night being done.

    When both hold, one 'now' job is queued — the campus date keys it, so a
    second reaping the same day adds nothing, and ON CONFLICT drops it if a
    'now' already exists for today. That last case is deliberate, not a missed
    retry: a 'now' job already present and terminal (done, or failed after its
    three attempts) means the day's ingest budget is spent, and the queue is
    built never to run a night a fourth time (migration 0026, Codex pass W). A
    night whose budget is gone is recovered by the next scheduled night, not
    forced again the same day onto work that just failed three times. Runs as
    the owner (every student's rows), through the owner_all policy. Returns
    (reaped, retried)."""
    now = now or datetime.now(tz=CAMPUS)
    reason = f"reaped: the run was still open {int(timeout.total_seconds() // 3600)}h after it started; " \
             "the worker did not record a finish (G7)"
    with engine.begin() as c:
        row = c.execute(text(
            "WITH reaped AS ("
            "  UPDATE runs SET status = 'failed', finished_at = now(), "
            "      failed_step = COALESCE(failed_step, 'stuck'), error = :reason "
            "  WHERE status = 'running' AND started_at < :cutoff "
            "  RETURNING id, student_id, kind, started_at), "
            "retried AS ("
            "  INSERT INTO jobs (student_id, kind, due_on) "
            "  SELECT r.student_id, 'now', :due FROM reaped r JOIN students s ON s.id = r.student_id "
            "  WHERE r.kind = 'nightly' AND s.state IN ('waitlist', 'active') "
            "    AND (EXISTS (SELECT 1 FROM student_secrets ss WHERE ss.student_id = r.student_id "
            "                 AND ss.canvas_token IS NOT NULL) "
            "         OR EXISTS (SELECT 1 FROM canvas_snapshots cs WHERE cs.student_id = r.student_id "
            "                    AND cs.endpoint = 'extension_sync')) "
            # An ingest never runs the night, so one open is no reason to skip its retry.
            "    AND NOT EXISTS (SELECT 1 FROM jobs j WHERE j.student_id = r.student_id AND j.kind <> 'ingest' "
            "                    AND (j.status = 'queued' "
            "                         OR (j.status = 'running' "
            "                             AND (j.lease_until > now() OR j.attempts < j.max_attempts)))) "
            "    AND NOT EXISTS (SELECT 1 FROM runs r2 WHERE r2.student_id = r.student_id "
            "                    AND r2.kind = 'nightly' AND r2.status IN ('ok', 'partial') "
            "                    AND r2.started_at >= r.started_at) "
            "  ON CONFLICT (student_id, kind, due_on) DO NOTHING RETURNING student_id) "
            "SELECT (SELECT count(*) FROM reaped) AS reaped, (SELECT count(*) FROM retried) AS retried"),
            {"reason": reason, "cutoff": now - timeout, "due": due_on(now)}).one()
    if row.reaped:
        log.warning("reaper: %d stuck run(s) failed, %d retry job(s) queued", row.reaped, row.retried)
    return int(row.reaped), int(row.retried)


def run_claimed(engine: Engine, job: Job, worker: str, runner: Callable[[uuid.UUID], Any]) -> str | None:
    """Run one claimed job through `runner(student_id)` (the night) and
    record it. A NightResult of ok or partial is done: partial is a step
    that failed and was logged in the run row, not a night to repeat."""
    seen = _listing_ticket(engine, job.student_id) if job.kind == "ingest" else None
    try:
        result = runner(job.student_id)
    except Exception as exc:                          # noqa: BLE001 - the job records it
        log.exception("job %s for %s crashed", job.id, job.student_id)
        return finish(engine, job, worker, False, f"{type(exc).__name__}: {exc}", again_after=seen)
    status = getattr(result, "status", None)
    ok = status in ("ok", "partial") if status is not None else bool(result)
    error = None if ok else f"{status}: {getattr(result, 'failed_step', '') or ''}"
    # Once, a repeat a no-op; and never for an ingest, which reads the listing and stages nothing.
    if ok and job.kind != "ingest" and milestones.record(engine, job.student_id, "first_run_finished"):
        funnel.Funnel.first_run(engine, job.student_id)   # the funnel's last step, at the student's first run
    return finish(engine, job, worker, ok, error, getattr(result, "run_id", None), again_after=seen)
