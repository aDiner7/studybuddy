from datetime import date, datetime
from zoneinfo import ZoneInfo

from studybuddy_server import scheduler

NY = ZoneInfo("America/New_York")


def test_fly_database_urls_are_normalised_and_the_app_role_is_created(migrated_db, owner_engine):
    from sqlalchemy import text

    from studybuddy_server import db
    assert db.normalise("postgres://u:p@h:5432/d") == "postgresql+psycopg://u:p@h:5432/d"
    assert db.normalise("postgresql://u@h/d") == "postgresql+psycopg://u@h/d"
    assert db.normalise("postgresql+psycopg://u@h/d") == "postgresql+psycopg://u@h/d"
    db.migrate(migrated_db["owner"], app_password="s3cret'quote")   # already at head; only the role step runs
    with owner_engine.connect() as c:
        row = c.execute(text("SELECT rolcanlogin, rolsuper, rolbypassrls, "
                             "pg_has_role('studybuddy_app_login', 'studybuddy_app', 'MEMBER') AS member "
                             "FROM pg_roles WHERE rolname = 'studybuddy_app_login'")).one()
    assert row.rolcanlogin and not row.rolsuper and not row.rolbypassrls and row.member
    db.migrate(migrated_db["owner"], app_password="again")           # re-keying is idempotent


def test_a_restarted_worker_does_not_run_the_days_check_again(owner_engine):
    """2026-09-17: three identical alerts in half an hour. `last_check` lived
    in the worker's memory, so every restart after 07:00 (a deploy, a secret
    change) ran the morning check again and sent it again. The day is
    claimed in the database, once, whichever process asks first."""
    from datetime import date
    day = date(2031, 3, 4)                      # a date no other test or run uses
    assert scheduler.claim_day(owner_engine, "check", day) is True
    assert scheduler.claim_day(owner_engine, "check", day) is False, "the restarted worker"
    assert scheduler.claim_day(owner_engine, "check", date(2031, 3, 5)) is True, "tomorrow is its own day"
    assert scheduler.claim_day(owner_engine, "backup", day) is True, "another clock task is its own claim"


def test_a_restarted_worker_does_not_back_up_again_the_same_day(owner_engine):
    """2026-09-29: seven backups in one evening of deploys. `last_backup` lived
    in the worker's memory like the check's once did, so every restart after
    04:00 dumped the database again. A backup that succeeded marks the day in
    the database; one that failed does not, so a restart still retries it."""
    from datetime import date
    day = date(2031, 4, 4)                      # a date no other test or run uses
    assert scheduler.marked(owner_engine, "backup_ok", day) is False, "nothing done yet: back up"
    scheduler.claim_day(owner_engine, "backup_ok", day)        # the backup that succeeded
    assert scheduler.marked(owner_engine, "backup_ok", day) is True, "the restarted worker skips it"
    assert scheduler.marked(owner_engine, "backup_ok", date(2031, 4, 5)) is False, "tomorrow is its own day"


def test_retention_waits_for_the_backup_and_retries_until_it_succeeds(owner_engine):
    """The retention sweep runs after the backup (so nothing is deleted before
    it is dumped) and is marked done only once it succeeds, so a failed or
    crashed sweep is tried again rather than skipping the day."""
    assert scheduler.RETENTION_AT_HOUR > scheduler.BACKUP_AT_HOUR
    day = date(2031, 7, 4)                      # a date no other test or run uses

    # With a backup configured, retention waits until today's backup is marked.
    assert scheduler.retention_due(owner_engine, day, backups_on=True) is False
    scheduler.claim_day(owner_engine, "backup_ok", day)
    assert scheduler.retention_due(owner_engine, day, backups_on=True) is True

    # A failed sweep leaves no done mark, so it stays due (the retry).
    assert scheduler.retention_due(owner_engine, day, backups_on=True) is True
    # Only a successful sweep marks the day; then it is no longer due.
    scheduler.claim_day(owner_engine, "retention_ok", day)
    assert scheduler.retention_due(owner_engine, day, backups_on=True) is False
    assert scheduler.retention_due(owner_engine, date(2031, 7, 5), backups_on=True) is False, "tomorrow needs its own backup"


def test_retention_with_no_backup_configured_has_nothing_to_wait_for(owner_engine):
    day = date(2031, 7, 6)                      # a date no other test or run uses
    assert scheduler.retention_due(owner_engine, day, backups_on=False) is True
    scheduler.claim_day(owner_engine, "retention_ok", day)
    assert scheduler.retention_due(owner_engine, day, backups_on=False) is False


def test_only_one_worker_sweeps_at_a_time(owner_engine):
    """A session advisory lock keeps two workers from sweeping at once; it is
    freed when the holder is done (or its session dies)."""
    with scheduler.retention_lock(owner_engine) as first:
        assert first is True
        with scheduler.retention_lock(owner_engine) as second:
            assert second is False, "a second worker cannot sweep while one holds the lock"
    with scheduler.retention_lock(owner_engine) as third:
        assert third is True, "the lock is free once the first worker is done"


def test_a_failed_backup_is_tried_again_within_the_day_not_every_minute(owner_engine):
    """Review 2026-09-30: `last_backup` was set before the backup ran, so one
    failure at 04:01 (an R2 blip) meant no backup that day unless a deploy
    happened to restart the worker. A failed backup is tried again an hour
    later; one that succeeded, or a day already marked, waits for tomorrow."""
    calls = []

    def flaky(mark):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("R2 unreachable")
        mark()

    at = datetime(2031, 6, 4, 4, 1, tzinfo=NY)                  # a date no other test or run uses
    after = scheduler.back_up(at, lambda: owner_engine, flaky)
    assert len(calls) == 1 and after == datetime(2031, 6, 4, 5, 1, tzinfo=NY), "failed: again in an hour"
    assert scheduler.marked(owner_engine, "backup_ok", at.date()) is False
    after = scheduler.back_up(after, lambda: owner_engine, flaky)
    assert len(calls) == 2 and after == datetime(2031, 6, 5, 4, 0, tzinfo=NY), "done: tomorrow at four"
    assert scheduler.marked(owner_engine, "backup_ok", at.date()) is True
    # A restarted worker on the same day asks the database and does not back up again.
    assert scheduler.back_up(datetime(2031, 6, 4, 9, 0, tzinfo=NY), lambda: owner_engine, flaky) == \
        datetime(2031, 6, 5, 4, 0, tzinfo=NY) and len(calls) == 2
    # The database itself unreachable is a failure like any other: again in an hour.
    def down():
        raise RuntimeError("no database")
    assert scheduler.back_up(datetime(2031, 6, 6, 4, 0, tzinfo=NY), down, flaky) == datetime(2031, 6, 6, 5, 0, tzinfo=NY)


def test_a_backup_is_marked_once_uploaded_and_a_failed_prune_does_not_undo_it():
    """Review 2026-09-30: the day was marked only after the old backups were
    pruned, so a prune that failed left a good dump unmarked: every restart
    uploaded again and the 07:00 check said the backup failed."""
    from studybuddy_server import backup

    class R2:
        def __init__(self):
            self.put = []

        def put_object(self, **kw):
            self.put.append(kw["Key"])

        def list_objects_v2(self, **kw):
            raise RuntimeError("list denied")

    r2, marks = R2(), []
    name = backup.run("postgresql://x", b"k" * 32, r2, "b", now=datetime(2031, 6, 7, 8, 0, tzinfo=NY),
                      dumper=lambda url: b"dump", uploaded=lambda: marks.append(1))
    assert r2.put == [name] and marks == [1], "uploaded, marked, and the prune's failure only logged"


def test_sentry_starts_only_when_a_dsn_is_set(monkeypatch):
    import sentry_sdk

    from studybuddy_server import monitoring
    calls: list[dict] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert monitoring.init_sentry() is False and calls == []
    monkeypatch.setenv("SENTRY_DSN", "https://key@o1.ingest.sentry.io/1")
    assert monitoring.init_sentry() is True
    assert len(calls) == 1 and calls[0]["dsn"] == "https://key@o1.ingest.sentry.io/1"
    assert calls[0]["send_default_pii"] is False and calls[0]["include_local_variables"] is False
    assert calls[0]["max_request_body_size"] == "never"


def test_the_worker_reports_to_sentry_before_its_loop(monkeypatch):
    """The nightly worker is its own process. Sentry started only in the web
    process, so a night that failed with every exception logged never reached
    Sentry. Its caught failures are log.exception calls, which Sentry's logging
    integration sends as events once the worker has started it."""
    from studybuddy_server import monitoring

    class Started(Exception):
        pass

    def started() -> bool:
        raise Started
    monkeypatch.setattr(monitoring, "init_sentry", started)
    import pytest
    with pytest.raises(Started):
        scheduler.main()


def test_a_logged_worker_failure_reaches_sentry_once_and_carries_no_student_data(monkeypatch):
    """Codex, 2026-09-28: Sentry attaches every frame's local variables and
    the request body by default, and send_default_pii does not scrub them. A
    failing night would have sent the settings' secrets, a student's email
    and course text. The event must still arrive, once, without them."""
    import json
    import logging

    import sentry_sdk
    from sentry_sdk.transport import Transport

    from studybuddy_server import monitoring

    class Captured(Transport):
        def __init__(self) -> None:
            super().__init__()
            self.events: list[dict] = []

        def capture_envelope(self, envelope) -> None:
            self.events += [i.get_event() for i in envelope.items if i.get_event()]

    sent = Captured()
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real_init(transport=sent, **kw))
    monkeypatch.setenv("SENTRY_DSN", "https://key@o1.ingest.sentry.io/1")

    # Built at run time: Sentry quotes source lines, so a literal would be found there.
    student, token, assignment = ("d.student" + "@mail.yu.edu", "7~secret" + "-canvas-token",
                                  "Essay on the Book" + " of Ruth")

    def sync(student: str, token: str, assignment: str) -> None:
        raise RuntimeError(f"Canvas refused the token for {student}")
    try:
        assert monitoring.init_sentry() is True
        try:
            sync(student, token, assignment)
        except RuntimeError:
            logging.getLogger("studybuddy_server.scheduler").exception("tick failed")
        sentry_sdk.flush()
    finally:
        real_init(dsn="")                        # off for the rest of the suite; a bare init() rereads SENTRY_DSN
    assert len(sent.events) == 1
    event = json.dumps(sent.events[0])
    assert "RuntimeError" in event
    for leaked in ("d.student@mail.yu.edu", "7~secret-canvas-token", "Book of Ruth"):
        assert leaked not in event, leaked


def test_a_malformed_dsn_does_not_stop_the_worker(monkeypatch):
    from studybuddy_server import monitoring
    monkeypatch.setenv("SENTRY_DSN", "not-a-dsn")
    assert monitoring.init_sentry() is False


def test_a_stopped_worker_exits_cleanly_rather_than_crashing(monkeypatch):
    """Sentry COAST-28, 2026-09-28: Fly stops a machine with SIGINT, which
    Python raises as KeyboardInterrupt in the idle sleep, so every deploy
    reported the worker as crashed. A stop is a clean exit."""
    def stopped() -> int:
        raise KeyboardInterrupt
    monkeypatch.setattr(scheduler, "main", stopped)
    assert scheduler.run() == 0
