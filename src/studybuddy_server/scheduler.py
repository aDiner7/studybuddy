"""The worker process (hosted-behavior §4, decision 2026-09-13): every
linked student's night is a job, queued the minute the student's own clock
passes their hour (Settings; 02:00 in the university's zone by default,
decision 2026-09-17), claimed under a lease and run one at a time, retried
on failure, and picked up again after a restart at any hour. The backup runs at 04:00 and
the on-call check at 07:00 by the clock. A crash inside a student's night
is that student's run row and a retry; a crash of this loop is a Fly
restart, and the next tick claims what is still open.
"""
from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, time as clock, timedelta
from typing import Any, Callable, Iterator

from sqlalchemy import Engine, text
from zoneinfo import ZoneInfo

CHECK_AT_HOUR = 7
BACKUP_AT_HOUR = 4
RETENTION_AT_HOUR = 5  # after the backup, so nothing is deleted before it is dumped
RETENTION_LOCK = 7_302_118_442   # pg advisory lock key: the retention sweep (distinct from outbox's)
SWEEP_AT_HOUR = 1      # the job boards, before the first night at 02:00
EMAIL_HOURS = (7, 22)
BACKUP_RETRY = timedelta(hours=1)
IDLE_SLEEP = 60
CAMPUS = ZoneInfo("America/New_York")
log = logging.getLogger(__name__)


def clock_due(now: datetime, hour: int, last: date | None, tz: ZoneInfo = CAMPUS) -> bool:
    """Whether a once-a-day clock task (the backup, the 07:00 check) is due:
    past its hour today and not yet done today. A restart after the hour
    runs it once rather than waiting a day."""
    local = now.astimezone(tz)
    return local.hour >= hour and last != local.date()


def claim_day(engine: Engine, name: str, day: date) -> bool:
    """Whether this caller is the one to run `name` for `day`: the first to
    ask, across restarts and across workers (2026-09-17, the morning alert
    sent three times in a day of deploys). `engine` is the owner's."""
    with engine.begin() as c:
        return c.execute(text(
            "INSERT INTO clock_marks (name, day) VALUES (:n, :d) ON CONFLICT DO NOTHING RETURNING day"),
            {"n": name, "d": day}).first() is not None


def marked(engine: Engine, name: str, day: date) -> bool:
    """Whether `name` is already marked done for `day` in the database: what
    a restarted worker asks before backing up again (2026-09-29, seven
    backups in an evening of deploys). `engine` is the owner's."""
    with engine.connect() as c:
        return c.execute(text("SELECT 1 FROM clock_marks WHERE name = :n AND day = :d"),
                         {"n": name, "d": day}).first() is not None


def retention_due(engine: Engine, day: date, backups_on: bool) -> bool:
    """Whether the retention sweep should run for `day`: not already done
    (marked `retention_ok`, so a worker before a restart does not sweep
    twice), and today's backup is in — unless no backup is configured, when
    there is nothing to wait for. Because the done mark is set only after a
    sweep succeeds (unlike a claim set up front), a failed or crashed sweep
    stays due and is tried again. `engine` is the owner's."""
    if marked(engine, "retention_ok", day):
        return False
    if backups_on and not marked(engine, "backup_ok", day):
        return False
    return True


@contextmanager
def retention_lock(engine: Engine) -> Iterator[bool]:
    """Hold a session advisory lock so only one worker sweeps at a time, like
    the outbox sweep (outbox.LOCK). Yields True if it was acquired, False if
    another worker holds it. A session lock, so a worker that dies frees it and
    the sweep is retried. Needs a real Postgres session (no PgBouncer
    transaction pooling in front of the database). `engine` is the owner's."""
    with engine.connect() as lock:
        got = bool(lock.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": RETENTION_LOCK}).scalar())
        try:
            yield got
        finally:
            # A lock not surely released is a connection thrown away, never one
            # back in the pool still holding it (as outbox does, Codex pass 4).
            if got:
                try:
                    if not lock.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": RETENTION_LOCK}).scalar():
                        lock.invalidate()
                except Exception:                     # noqa: BLE001
                    log.exception("retention: could not release the sweep lock")
                    lock.invalidate()


def back_up(now: datetime, owner: Callable[[], Engine], run: Callable[[Callable[[], Any]], Any]) -> datetime:
    """Today's backup, unless the database says it is done; return when to
    look again. Done, or done already by a worker before a restart: tomorrow
    at BACKUP_AT_HOUR. Failed, the database included: BACKUP_RETRY from now,
    so an R2 blip at 04:01 is not a day without a backup (review
    2026-09-30), and not a dump every minute either. `run` backs up and
    calls the mark it is given the moment the dump is uploaded."""
    local = now.astimezone(CAMPUS)
    day = local.date()
    try:
        engine = owner()
        if not marked(engine, "backup_ok", day):
            run(lambda: claim_day(engine, "backup_ok", day))   # what the 07:00 check looks for
    except Exception:                                 # noqa: BLE001 - logged, the loop goes on
        retry = local + BACKUP_RETRY
        log.exception("backup failed; trying again at %s", f"{retry:%H:%M}")
        return retry
    return datetime.combine(day + timedelta(days=1), clock(BACKUP_AT_HOUR), tzinfo=CAMPUS)


def sweep_aside(engine: Engine, sweep: Callable[[Engine], Any] | None = None) -> threading.Thread:
    """Read the job boards on a thread of their own (plan 2026-10-11, F1): a board that answers slowly holds that
    thread, never this loop, so the nights, the emails and the backup still run (Codex, 2026-10-11)."""
    if sweep is None:
        from studybuddy_server import board_feed
        sweep = board_feed.sweep

    def run() -> None:
        try:
            sweep(engine)
        except Exception:                             # noqa: BLE001
            log.exception("the board sweep failed")
    t = threading.Thread(target=run, name="board-sweep", daemon=True)
    t.start()
    return t


def tick(engine: Engine, worker: str, runner: Callable[[uuid.UUID], Any], now: datetime | None = None,
         state: dict | None = None, expiry: Callable[[date], None] | None = None,
         ingester: Callable[[uuid.UUID], Any] | None = None) -> str:
    """One turn of the loop, as a function so a test can run it: the expiry
    pass once per campus date, then the nights whose students' clocks have
    passed their hour (every turn; the queue is unique per student and
    local date), then claim and run one. Returns what happened. An 'ingest'
    job goes to `ingester`, never to the night's `runner`."""
    from studybuddy_server import jobs
    now = now or datetime.now(tz=CAMPUS)
    state = state if state is not None else {}
    due = jobs.due_on(now)
    if state.get("enqueued_for") != due:
        if expiry is not None:
            try:
                expiry(due)
            except Exception:                         # noqa: BLE001
                log.exception("expiry pass failed")
        state["enqueued_for"] = due
    added = jobs.enqueue_nights(engine, now)
    if added:
        log.info("%d night(s) queued at %s", added, now.isoformat(timespec="minutes"))
    job = jobs.claim(engine, worker)
    if job is None:
        # Nothing left to claim: tonight's batch is over. The dead-man's
        # switch hears it once per night, and only when something ran,
        # so the switch still proves the night and not just the process.
        if state.get("heartbeat_for") != due and state.get("ran_for") == due:
            from studybuddy_server import alert
            alert.heartbeat()
            state["heartbeat_for"] = due
        return "idle"
    if job.kind == "ingest":
        # Not a night: it must not wake the dead-man's switch, which proves the night ran.
        log.info("job %s: student %s ingest of %s, attempt %d", job.id, job.student_id, job.due_on, job.attempts)
        outcome = jobs.run_claimed(engine, job, worker, ingester)
        log.info("job %s: %s", job.id, outcome)
        return outcome or "lost"
    state["ran_for"] = due
    log.info("job %s: student %s night of %s, attempt %d", job.id, job.student_id, job.due_on, job.attempts)
    outcome = jobs.run_claimed(engine, job, worker, runner)
    log.info("job %s: %s", job.id, outcome)
    return outcome or "lost"


def main() -> int:
    from studybuddy_server import monitoring
    monitoring.init_sentry()
    import anthropic
    from studybuddy_server import alert, billing, extension, jobs
    from studybuddy_server.db import app_engine, billing_engine, migrate_engine
    from studybuddy_server.nightly import night_for, run_ingest, run_night
    from studybuddy_server.settings import ServerSettings
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = ServerSettings.from_env()
    engine = app_engine(settings.database_url)
    billing_db = billing_engine()
    worker = jobs.worker_name()
    api = anthropic.Anthropic()
    google = (settings.google_client_id, settings.google_client_secret)

    def runner(sid: uuid.UUID):
        if extension.uses_extension(engine, sid):
            # Read by the student's Canvas extension: no token to renew, nothing to mirror (decision 2026-10-12).
            return run_night(engine, sid, extension.ReplayClient(engine, sid), api,
                             paywall=bool(settings.payment_link))
        return night_for(engine, sid, settings.master_keys, api, google=google, paywall=bool(settings.payment_link))

    def ingester(sid: uuid.UUID):
        # A token pasted since the send was queued: the night reads Canvas itself, so there is nothing to replay.
        if not extension.uses_extension(engine, sid):
            return True
        return run_ingest(engine, sid, extension.ReplayClient(engine, sid))

    def expiry(due: date) -> None:
        # Billing off (decision 2026-10-03): no account runs out, none is purged; referrals off still reopens.
        expired, purged = billing.nightly_accounts(billing_db, due, bool(settings.payment_link), settings.referrals)
        if expired or purged:
            log.info("accounts: %d expired, %d purged", expired, purged)

    state: dict = {}
    # Retention waits for the day's backup; with none configured there is nothing to wait for.
    backups_on = bool(os.environ.get("STUDYBUDDY_BACKUP_KEY") and os.environ.get("STUDYBUDDY_R2_BUCKET"))
    last_check: date | None = None
    last_retention: date | None = None
    last_sweep: date | None = None
    last_emails: tuple | None = None
    next_backup: datetime | None = None
    log.info("worker %s: the night is a job table; backup at %02d:00, check at %02d:00", worker, BACKUP_AT_HOUR,
             CHECK_AT_HOUR)
    while True:
        now = datetime.now(tz=CAMPUS)
        if clock_due(now, CHECK_AT_HOUR, last_check):
            last_check = now.date()
            try:
                owner = migrate_engine()
                if claim_day(owner, "check", last_check):
                    # Settle the runs a dead worker left open before the check reads them, so a stuck
                    # row is a failure with a reason and a retry, not a night forever "running" (G7).
                    try:
                        jobs.reap_stuck_runs(owner)
                    except Exception:                 # noqa: BLE001 - the check still runs without it
                        log.exception("the stuck-run reaper failed")
                    alert.run_check(owner)
            except Exception:                         # noqa: BLE001
                log.exception("the 07:00 check itself failed")
        if clock_due(now, SWEEP_AT_HOUR, last_sweep):
            # The public job boards, read once for everyone before the nights take from them (plan 2026-10-11, F1).
            last_sweep = now.date()
            try:
                if claim_day(migrate_engine(), "boards", last_sweep):
                    sweep_aside(engine)
            except Exception:                         # noqa: BLE001
                log.exception("the board sweep failed")
        if EMAIL_HOURS[0] <= now.hour < EMAIL_HOURS[1] and last_emails != (now.date(), now.hour):
            # Account emails (2026-10-08): each kind once a student, never news, at waking hours. Hourly,
            # so a send whose answer was lost is asked again under its key within the day.
            last_emails = (now.date(), now.hour)
            try:
                owner = migrate_engine()
                if claim_day(owner, f"emails:{now.hour:02d}", now.date()):
                    from studybuddy_server import checkin, outbox
                    log.info("account emails: %d sent", outbox.sweep(owner, settings.base_url, settings.csrf_secret))
                    # The weekly check-in (G5), on the same waking-hour sweep: once a student a week, near its end.
                    log.info("weekly check-ins: %d sent", checkin.sweep(owner, settings.base_url, settings.csrf_secret))
            except Exception:                         # noqa: BLE001
                log.exception("account emails failed")
            try:
                # Work Canvas newly marks missing (decision 2026-11-28): at most one email a student a day, on its
                # own so the other senders' failures never skip it (Codex pass 1).
                owner = migrate_engine()
                if claim_day(owner, f"missing:{now.hour:02d}", now.date()):
                    from studybuddy_server import missing_work
                    log.info("missing-work emails: %d sent", missing_work.sweep(owner, settings.base_url,
                                                                                 settings.csrf_secret))
            except Exception:                         # noqa: BLE001
                log.exception("missing-work emails failed")
        if now.hour >= BACKUP_AT_HOUR and (next_backup is None or now >= next_backup) \
                and os.environ.get("STUDYBUDDY_BACKUP_KEY") and os.environ.get("STUDYBUDDY_R2_BUCKET"):
            def run_backup(mark: Callable[[], Any]) -> None:
                from studybuddy_server import backup
                from studybuddy_server.db import normalise
                backup.run(normalise(os.environ["STUDYBUDDY_MIGRATION_DATABASE_URL"]), backup.backup_key(),
                           backup.r2_client(), os.environ["STUDYBUDDY_R2_BUCKET"], uploaded=mark)
            # A worker before this restart may have done today's already (2026-09-29).
            next_backup = back_up(now, migrate_engine, run_backup)
        if clock_due(now, RETENTION_AT_HOUR, last_retention):
            # Delete aged canvas_snapshots and extension_files (G6, docs/retention.md),
            # but only once today's backup has been dumped, so nothing is deleted
            # before it is saved. The day is marked done only after the sweep
            # succeeds, so a failed sweep or a tick before the backup finishes is
            # tried again rather than skipping the day; a success stops it for today.
            try:
                owner = migrate_engine()
                with retention_lock(owner) as got:    # one worker at a time
                    if got and retention_due(owner, now.date(), backups_on):
                        from studybuddy_server import retention
                        gone = retention.run(owner)
                        claim_day(owner, "retention_ok", now.date())   # mark only after it succeeds
                        last_retention = now.date()
                        log.info("retention: %d snapshot(s), %d extension file(s), %d person fact(s) deleted",
                                 gone["snapshots"], gone["extension_files"], gone["person_facts"])
                    elif got and marked(owner, "retention_ok", now.date()):
                        last_retention = now.date()    # already done today; stop re-checking this process
                    # else: another worker holds the lock, or today's backup is not in yet —
                    # leave it due and try next tick
            except Exception:                         # noqa: BLE001
                log.exception("retention failed")
        try:
            outcome = tick(engine, worker, runner, now, state, expiry, ingester)
        except Exception:                             # noqa: BLE001 - the loop itself survives
            log.exception("tick failed")
            outcome = "idle"
        if outcome == "idle":
            time.sleep(IDLE_SLEEP)


def run() -> int:
    """Fly stops a machine with SIGINT, which arrives as KeyboardInterrupt,
    usually in the idle sleep. That is a stop, not a crash, so it exits 0
    and never reaches Sentry as an unhandled error (COAST-28, 2026-09-28)."""
    try:
        return main()
    except KeyboardInterrupt:
        log.info("worker stopped")
        return 0


if __name__ == "__main__":
    raise SystemExit(run())
