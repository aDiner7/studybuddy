"""The night is a job table (decision 2026-09-13): queued once per student
per campus date, claimed under a lease, retried, picked up after a restart."""
import json
import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from studybuddy_server import alert, jobs, scheduler
from studybuddy_server.nightly import NightResult
from tests.server.test_ingest import _linked_student, keys  # noqa: F401

NY = ZoneInfo("America/New_York")
AT_THREE = datetime(2026, 9, 14, 3, 0, tzinfo=NY)         # past every default-hour student's 02:00


@pytest.fixture(autouse=True)
def clean_jobs(owner_engine):
    """The database is shared across the session; a claim takes the oldest
    due job of anyone, so each test starts with an empty queue."""
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM jobs"))


def _two(owner_engine, app_engine, keys):
    return _linked_student(owner_engine, app_engine, keys), _linked_student(owner_engine, app_engine, keys)


def _only(owner_engine, *sids):
    """Every linked student in the shared test database gets a job; keep
    the test's own so a claim cannot pick a stranger's."""
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM jobs WHERE NOT (student_id = ANY(:k))"), {"k": list(sids)})


def test_due_on_turns_over_at_one_in_the_morning():
    assert jobs.due_on(datetime(2026, 9, 14, 0, 30, tzinfo=NY)).isoformat() == "2026-09-13"
    assert jobs.due_on(datetime(2026, 9, 14, 1, 0, tzinfo=NY)).isoformat() == "2026-09-14"
    assert jobs.due_on(datetime(2026, 9, 14, 23, 59, tzinfo=NY)).isoformat() == "2026-09-14"


def test_enqueue_is_one_job_per_linked_student_per_night(owner_engine, app_engine, keys):
    a, b = _two(owner_engine, app_engine, keys)
    with owner_engine.begin() as c:                  # an unlinked student gets no job
        c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'u@y.edu')"), {"g": uuid.uuid4().hex})
    now = datetime(2026, 9, 17, 2, 30, tzinfo=NY)            # past the default hour, 02:00 in the university's zone
    due = now.date()
    assert jobs.enqueue_nights(app_engine, now) >= 2          # ours, plus other tests' linked students
    assert jobs.enqueue_nights(app_engine, now) == 0
    with owner_engine.connect() as c:
        mine = c.execute(text("SELECT student_id FROM jobs WHERE due_on = :d AND student_id = ANY(:k)"),
                         {"d": due, "k": [a, b]}).scalars().all()
        unlinked = c.execute(text("SELECT count(*) FROM jobs j JOIN students s ON s.id = j.student_id "
                                  "WHERE s.email = 'u@y.edu'")).scalar_one()
    assert set(mine) == {a, b} and unlinked == 0


def test_claim_leases_the_oldest_due_job_and_a_lapsed_lease_is_claimable_again(owner_engine, app_engine, keys):
    a, b = _two(owner_engine, app_engine, keys)
    jobs.enqueue_nights(app_engine, AT_THREE)
    _only(owner_engine, a, b)
    first = jobs.claim(app_engine, "w1")
    second = jobs.claim(app_engine, "w1")
    assert first and second and {first.student_id, second.student_id} == {a, b}
    assert first.attempts == 1 and jobs.claim(app_engine, "w1") is None
    with owner_engine.connect() as c:
        lease, status = c.execute(text("SELECT lease_until, status FROM jobs WHERE id = :i"), {"i": first.id}).one()
    assert status == "running" and lease is not None
    with owner_engine.begin() as c:                  # the worker died: its lease runs out
        c.execute(text("UPDATE jobs SET lease_until = now() - interval '1 minute' WHERE id = :i"), {"i": first.id})
    again = jobs.claim(app_engine, "w2")
    assert again and again.id == first.id and again.attempts == 2
    # The dead worker cannot finish what it no longer holds.
    assert jobs.finish(app_engine, first, "w1", True) is None
    assert jobs.finish(app_engine, again, "w2", True) == "done"


def test_a_failure_waits_and_retries_then_gives_up(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    jobs.enqueue_nights(app_engine, AT_THREE)
    _only(owner_engine, sid)
    outcomes = []
    for _ in range(3):
        with owner_engine.begin() as c:              # skip the wait between attempts
            c.execute(text("UPDATE jobs SET not_before = now()"))
        job = jobs.claim(app_engine, "w")
        assert job is not None
        outcomes.append(jobs.finish(app_engine, job, "w", False, "boom"))
    assert outcomes == ["queued", "queued", "failed"]
    with owner_engine.connect() as c:
        row = c.execute(text("SELECT attempts, last_error, not_before > now() FROM jobs")).one()
    assert row.attempts == 3 and row.last_error == "boom"
    assert jobs.claim(app_engine, "w") is None       # failed for the night: nothing to claim


def test_a_tick_enqueues_once_per_night_then_runs_one_job(owner_engine, app_engine, keys):
    a, b = _two(owner_engine, app_engine, keys)
    ran, state = [], {}
    now = datetime(2026, 9, 14, 1, 5, tzinfo=NY)     # before anyone's hour: the tick itself queues nothing

    def runner(sid):
        ran.append(sid)
        with owner_engine.begin() as c:
            run = c.execute(text("INSERT INTO runs (student_id, kind, status) VALUES (:s, 'nightly', 'ok') RETURNING id"),
                            {"s": sid}).scalar_one()
        return NightResult(run_id=run, status="ok")
    expiries = []
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 14, 2, 5, tzinfo=NY))   # the two nights, past their hour
    _only(owner_engine, a, b)
    state = {"enqueued_for": jobs.due_on(now)}      # the expiry pass this tick would do, already done
    assert scheduler.tick(app_engine, "w", runner, now, state, expiries.append) == "done"
    assert scheduler.tick(app_engine, "w", runner, now, state) == "done"
    assert scheduler.tick(app_engine, "w", runner, now, state) == "idle"
    assert set(ran) == {a, b} and expiries == [] and state["enqueued_for"] == jobs.due_on(now)
    # A fresh state runs the expiry pass once for the campus date.
    fresh = {}
    scheduler.tick(app_engine, "w", runner, now, fresh, expiries.append)
    assert expiries == [jobs.due_on(now)] and fresh["enqueued_for"] == jobs.due_on(now)
    with owner_engine.connect() as c:
        rows = c.execute(text("SELECT status, run_id IS NOT NULL FROM jobs WHERE student_id = ANY(:k)"),
                         {"k": [a, b]}).all()
    assert len(rows) == 2 and all(r[0] == "done" and r[1] for r in rows)


def test_a_crashing_night_is_queued_again_and_a_partial_one_is_done(owner_engine, app_engine, keys):
    a, b = _two(owner_engine, app_engine, keys)
    now = datetime(2026, 9, 14, 1, 5, tzinfo=NY)     # before anyone's hour: the tick itself queues nothing
    calls = {}

    def runner(sid):
        calls[sid] = calls.get(sid, 0) + 1
        if sid == a:
            raise RuntimeError("canvas down")
        with owner_engine.begin() as c:
            run = c.execute(text("INSERT INTO runs (student_id, kind, status) VALUES (:s, 'nightly', 'partial') "
                                 "RETURNING id"), {"s": sid}).scalar_one()
        return NightResult(run_id=run, status="partial", failed_step="stage_notes")
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 14, 2, 5, tzinfo=NY))
    _only(owner_engine, a, b)
    state = {"enqueued_for": jobs.due_on(now)}
    outcomes = {scheduler.tick(app_engine, "w", runner, now, state) for _ in range(2)}
    assert outcomes == {"queued", "done"}
    with owner_engine.connect() as c:
        status = dict(c.execute(text("SELECT student_id, status FROM jobs")).all())
        err = c.execute(text("SELECT last_error FROM jobs WHERE student_id = :s"), {"s": a}).scalar_one()
    assert status == {a: "queued", b: "done"} and err.startswith("RuntimeError: canvas down")


def test_clock_tasks_run_once_a_day_and_after_a_late_start():
    at_8 = datetime(2026, 9, 14, 8, 0, tzinfo=NY)
    assert scheduler.clock_due(at_8, 7, None) and not scheduler.clock_due(at_8, 7, at_8.date())
    assert not scheduler.clock_due(datetime(2026, 9, 14, 6, 59, tzinfo=NY), 7, None)
    assert scheduler.clock_due(datetime(2026, 9, 15, 7, 0, tzinfo=NY), 7, at_8.date())


def test_the_morning_check_names_a_queue_that_has_stalled(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    jobs.enqueue_nights(app_engine, AT_THREE)
    _only(owner_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET created_at = now() - interval '5 hours'"))
    report = alert.check(owner_engine, datetime.now(tz=NY))
    assert any("oldest due night job has waited 5h" in ln for ln in report.lines), report.lines


def test_a_worker_that_dies_on_the_last_attempt_leaves_a_failed_job_not_a_fourth_run(owner_engine, app_engine, keys):
    """Codex pass W: a lapsed lease is not a free retry past the limit."""
    sid = _linked_student(owner_engine, app_engine, keys)
    jobs.enqueue_nights(app_engine, AT_THREE)
    _only(owner_engine, sid)
    for n in range(3):
        job = jobs.claim(app_engine, f"w{n}")
        assert job is not None and job.attempts == n + 1
        with owner_engine.begin() as c:              # the worker dies each time
            c.execute(text("UPDATE jobs SET lease_until = now() - interval '1 second' WHERE id = :i"), {"i": job.id})
    assert jobs.claim(app_engine, "w9") is None
    with owner_engine.connect() as c:
        status, attempts, err = c.execute(text("SELECT status, attempts, last_error FROM jobs WHERE student_id = :s"),
                                          {"s": sid}).one()
    assert (status, attempts) == ("failed", 3) and "lease lapsed" in err


def test_the_heartbeat_goes_once_per_night_and_only_after_something_ran(owner_engine, app_engine, keys, monkeypatch):
    """Codex pass W: the dead-man's switch proves the night, not the process."""
    sid = _linked_student(owner_engine, app_engine, keys)
    beats = []
    monkeypatch.setattr(alert, "heartbeat", lambda *a, **k: beats.append(1) or True)
    now = datetime(2026, 9, 14, 1, 5, tzinfo=NY)             # before anyone's hour: the tick queues nothing
    due = jobs.due_on(now)
    state = {"enqueued_for": due}
    assert scheduler.tick(app_engine, "w", lambda s: None, now, state) == "idle" and beats == []   # nothing ran yet
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 14, 2, 5, tzinfo=NY))
    _only(owner_engine, sid)
    assert scheduler.tick(app_engine, "w", lambda s: NightResult(run_id=None, status="ok"), now, state) == "done"
    assert scheduler.tick(app_engine, "w", lambda s: None, now, state) == "idle" and beats == [1]
    assert scheduler.tick(app_engine, "w", lambda s: None, now, state) == "idle" and beats == [1]   # once


def test_a_run_the_student_asked_for_is_claimed_like_a_night(owner_engine, app_engine, keys):
    """The first ingest and the Refresh from Canvas button are the same job kind, run by
    the same worker (2026-09-15)."""
    a, b = _two(owner_engine, app_engine, keys)
    assert jobs.request_now(app_engine, a) is True
    assert jobs.request_now(app_engine, a) is False      # one per student per local date
    _only(owner_engine, a, b)
    job = jobs.claim(app_engine, "w1")
    assert job is not None and job.kind == "now" and job.student_id == a
    assert jobs.run_claimed(app_engine, job, "w1", lambda sid: NightResult(run_id=None, status="ok")) == "done"
    state = jobs.latest_run_job(app_engine, a)
    assert state["kind"] == "now" and state["status"] == "done"
    assert jobs.latest_run_job(app_engine, b) is None


def test_an_ingest_job_goes_to_the_ingester_and_is_no_first_run(owner_engine, app_engine, keys):
    from studybuddy_server import milestones
    a, _ = _two(owner_engine, app_engine, keys)
    _only(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'ingest', CURRENT_DATE)"), {"s": a})
    nights, ingests = [], []

    def runner(sid):
        nights.append(sid)
        return NightResult(run_id=None, status="ok")

    def ingester(sid):
        ingests.append(sid)
        return NightResult(run_id=None, status="ok")
    now = datetime(2026, 9, 14, 1, 5, tzinfo=NY)     # before anyone's hour: the tick itself queues nothing
    assert scheduler.tick(app_engine, "w", runner, now, {"enqueued_for": jobs.due_on(now)},
                          ingester=ingester) == "done"
    assert ingests == [a] and nights == []
    assert "first_run_finished" not in milestones.reached(app_engine, a), "an ingest is not the student's first run"


@pytest.mark.parametrize("outcome", ["ok", "failed for good", "crashed"])
@pytest.mark.parametrize("lands", [True, False])
def test_a_send_landing_during_an_ingest_is_read_by_another(owner_engine, app_engine, outcome, lands):
    """Codex review of §0, P1 (passes 1 and 2): the replay holds the listing it started with, so a send landing
    mid-ingest (its /canvas/ext/run finding the row running) arms it again. Done or failed on its last attempt
    alike, and inside the job's own finish, so no step after it can be lost. With no newer send, it stays put."""
    from studybuddy_server import extension
    from tests.server.test_extension import _cid, _snapshot, _student
    sid, cid = _student(owner_engine), _cid()
    extension.take_snapshot(app_engine, sid, _snapshot(cid))
    _only(owner_engine)
    assert jobs.request_ingest(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET max_attempts = 1 WHERE student_id = :s"), {"s": sid})   # its last attempt
    job = jobs.claim(app_engine, "w")
    assert job is not None and job.student_id == sid

    def ingester(s):
        extension.ReplayClient(app_engine, s)                    # listing A, ticket 1
        if lands:
            extension.take_snapshot(app_engine, s, _snapshot(cid).model_copy(update={"ticket": 2}))   # B lands
            assert not jobs.request_ingest(app_engine, s), "its run call finds the ingest running"
        if outcome == "crashed":
            raise RuntimeError("the replay broke")
        return NightResult(run_id=None, status="ok" if outcome == "ok" else "failed")
    finished = jobs.run_claimed(app_engine, job, "w", ingester)
    assert finished == ("done" if outcome == "ok" else "failed")
    with owner_engine.begin() as c:
        row = c.execute(text("SELECT status, attempts FROM jobs WHERE student_id = :s AND kind = 'ingest'"),
                        {"s": sid}).one()
    if lands:
        assert tuple(row) == ("queued", 0), "listing B is read by a second pass, with its own attempts"
    else:
        assert row.status == finished, "nothing newer: no second pass"


@pytest.mark.parametrize("newer", [True, False])
def test_an_ingest_whose_worker_died_on_its_last_attempt_still_reads_a_newer_send(owner_engine, app_engine,
                                                                                   newer):
    """Codex review of §0, pass 3: the worker died mid-ingest on its last attempt, so no finish ran. The lapsed
    lease is failed by claim_job, unless a send landed after the claim: then it is armed again, not dropped."""
    from studybuddy_server import extension
    from tests.server.test_extension import _cid, _snapshot, _student
    sid, cid = _student(owner_engine), _cid()
    extension.take_snapshot(app_engine, sid, _snapshot(cid))
    _only(owner_engine)
    assert jobs.request_ingest(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET max_attempts = 1 WHERE student_id = :s"), {"s": sid})
    job = jobs.claim(app_engine, "dead")
    assert job is not None and job.student_id == sid
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT seen_ticket FROM jobs WHERE id = :i"), {"i": job.id}).scalar() == 1, \
            "the claim records which listing the ingest starts from"
    if newer:
        extension.take_snapshot(app_engine, sid, _snapshot(cid).model_copy(update={"ticket": 2}))
    with owner_engine.begin() as c:            # the worker died: no finish, and its lease has run out
        c.execute(text("UPDATE jobs SET lease_until = now() - interval '1 minute' WHERE id = :i"), {"i": job.id})
    again = jobs.claim(app_engine, "w")
    with owner_engine.begin() as c:
        row = c.execute(text("SELECT status, attempts, seen_ticket FROM jobs WHERE id = :i"), {"i": job.id}).one()
    if newer:
        assert again is not None and again.id == job.id, "armed again and taken at once"
        assert tuple(row) == ("running", 1, 2), "a fresh attempt, from listing B"
    else:
        assert again is None and row.status == "failed", "nothing newer: the dead attempt fails as before"


def test_a_send_racing_the_lapse_waits_for_it_and_arms_the_failed_row(owner_engine, app_engine):
    """Codex review of §0, pass 4: the claim that fails a dead last attempt saw no newer listing, and listing B
    lands while that claim is still open. B's run call waits on the row the claim holds, then finds it failed
    and arms it: B is read, not dropped between the claim's check and its commit."""
    import threading
    import time
    from studybuddy_server import extension
    from tests.server.test_extension import _cid, _snapshot, _student
    sid, cid = _student(owner_engine), _cid()
    extension.take_snapshot(app_engine, sid, _snapshot(cid))
    _only(owner_engine)
    assert jobs.request_ingest(app_engine, sid)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET max_attempts = 1 WHERE student_id = :s"), {"s": sid})
    job = jobs.claim(app_engine, "dead")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET lease_until = now() - interval '1 minute' WHERE id = :i"), {"i": job.id})
    conn = app_engine.connect()
    trans = conn.begin()
    assert conn.execute(text("SELECT * FROM claim_job('w', interval '1 hour')")).first() is None   # failed, open
    answer = {}

    def send_b():
        extension.take_snapshot(app_engine, sid, _snapshot(cid).model_copy(update={"ticket": 2}))
        answer["queued"] = jobs.request_ingest(app_engine, sid)
    t = threading.Thread(target=send_b)
    t.start()
    time.sleep(0.5)
    assert "queued" not in answer, "B's run call waits for the claim that holds the row"
    trans.commit()
    conn.close()
    t.join(10)
    assert answer.get("queued") is True
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT status FROM jobs WHERE id = :i"), {"i": job.id}).scalar() == "queued"


@pytest.mark.parametrize("ticket", [10 ** 20, "abc"])
def test_one_students_odd_ticket_never_stops_anyones_claim(owner_engine, app_engine, ticket):
    """Security review of 0168: claim_job reads every lapsed ingest's listing ticket, so a value an integer
    cast refuses would abort the one claim function every student's work goes through."""
    from studybuddy_server import extension
    from tests.server.test_extension import _student
    a, b = _student(owner_engine), _student(owner_engine)
    _only(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload) "
                       "VALUES (:s, 'extension_sync', 0, CAST(:p AS jsonb))"), {"s": a, "p": json.dumps({"ticket": ticket})})
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status, attempts, max_attempts, lease_until, "
                       "seen_ticket) VALUES (:s, 'ingest', CURRENT_DATE, 'running', 1, 1, now() - interval '1 minute', 1)"),
                  {"s": a})
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'ingest', CURRENT_DATE)"), {"s": b})
    job = jobs.claim(app_engine, "w")
    assert job is not None, "the claim ran"
    with pytest.raises(ValueError):
        extension.Snapshot.model_validate({"origin": "https://yu.instructure.com", "user_id": 1, "courses": [],
                                           "ticket": 2 ** 31})


def test_a_student_with_a_live_job_has_no_second_one_claimed(owner_engine, app_engine, keys):
    """Two workers: an ingest and a night for one student never run at once, or an older replay finishing last
    would write over the newer one (Codex review of §0, P1)."""
    a, b = _two(owner_engine, app_engine, keys)
    _only(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status, lease_until, worker) "
                       "VALUES (:s, 'now', CURRENT_DATE, 'running', now() + interval '1 hour', 'w1')"), {"s": a})
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'ingest', CURRENT_DATE)"), {"s": a})
    assert jobs.claim(app_engine, "w2") is None, "a's ingest waits for a's run"
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'ingest', CURRENT_DATE)"), {"s": b})
    job = jobs.claim(app_engine, "w2")
    assert job is not None and job.student_id == b, "another student's work is not held up"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET lease_until = now() - interval '1 minute' WHERE student_id = :s "
                       "AND kind = 'now'"), {"s": a})
    job = jobs.claim(app_engine, "w3")
    # Either of a's jobs: both were queued in one transaction, so they tie in claim order.
    assert job is not None and job.student_id == a, "a lapsed lease blocks nothing"


def test_the_setup_page_reports_the_run_not_a_later_ingest(owner_engine, app_engine, keys):
    a, _ = _two(owner_engine, app_engine, keys)
    _only(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status, created_at) "
                       "VALUES (:s, 'now', CURRENT_DATE, 'failed', now() - interval '1 hour')"), {"s": a})
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status) VALUES (:s, 'ingest', CURRENT_DATE, 'done')"),
                  {"s": a})
    state = jobs.latest_run_job(app_engine, a)
    assert state["kind"] == "now" and state["status"] == "failed"


def test_a_finished_run_records_the_first_run_milestone_once(owner_engine, app_engine, keys):
    from studybuddy_server import milestones
    a, _ = _two(owner_engine, app_engine, keys)
    for _ in range(2):
        assert jobs.request_now(app_engine, a, datetime(2026, 9, 16, 12, 0, tzinfo=NY)) in (True, False)
        job = jobs.claim(app_engine, "w1")
        if job is not None:
            jobs.run_claimed(app_engine, job, "w1", lambda sid: NightResult(run_id=None, status="ok"))
    assert "first_run_finished" in milestones.reached(app_engine, a)
    assert milestones.record(app_engine, a, "first_run_finished") is False


def test_a_finished_run_emits_the_first_run_funnel_event_once(owner_engine, app_engine, keys):
    """The funnel's last step (G1): the student's first run. Emitted with the
    milestone, so a later successful run does not re-count it."""
    from studybuddy_server import funnel
    a, b = _two(owner_engine, app_engine, keys)
    assert ("first_run", "done") not in funnel.events(app_engine, a)
    assert jobs.request_now(app_engine, a, datetime(2026, 9, 16, 12, 0, tzinfo=NY)) is True
    job = jobs.claim(app_engine, "w1")
    assert job is not None and job.student_id == a
    jobs.run_claimed(app_engine, job, "w1", lambda sid: NightResult(run_id=None, status="ok"))
    assert funnel.events(app_engine, a)[("first_run", "done")][2] == 1
    # A second successful run on another day: the milestone is spent, so the step is not re-counted.
    assert jobs.request_now(app_engine, a, datetime(2026, 9, 17, 12, 0, tzinfo=NY)) is True
    job = jobs.claim(app_engine, "w1")
    assert job is not None and job.student_id == a
    jobs.run_claimed(app_engine, job, "w1", lambda sid: NightResult(run_id=None, status="ok"))
    assert funnel.events(app_engine, a)[("first_run", "done")][2] == 1
    assert ("first_run", "done") not in funnel.events(app_engine, b)


def test_a_failed_first_run_does_not_emit_the_first_run_funnel_event(owner_engine, app_engine, keys):
    """A failed run is not the first run: the step is reached when one succeeds."""
    from studybuddy_server import funnel
    a, b = _two(owner_engine, app_engine, keys)
    assert jobs.request_now(app_engine, a, datetime(2026, 9, 16, 12, 0, tzinfo=NY)) is True
    _only(owner_engine, a, b)
    job = jobs.claim(app_engine, "w1")
    assert job is not None and job.student_id == a
    jobs.run_claimed(app_engine, job, "w1", lambda sid: NightResult(run_id=None, status="failed", failed_step="x"))
    assert ("first_run", "done") not in funnel.events(app_engine, a)


def _prefs(owner_engine, sid, tz=None, hour=2, days="1111111"):
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO preferences (student_id, run_tz, run_hour, run_days) VALUES (:s, :z, :h, :d) "
                       "ON CONFLICT (student_id) DO UPDATE SET run_tz = :z, run_hour = :h, run_days = :d"),
                  {"s": sid, "z": tz, "h": hour, "d": days})


def _mine(owner_engine, sid):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT due_on FROM jobs WHERE student_id = :s ORDER BY due_on"), {"s": sid}).scalars().all()


def test_a_night_is_queued_when_the_students_own_clock_passes_their_hour(owner_engine, app_engine, keys):
    """Ari, 2026-09-17: the night runs at the student's hour in their zone,
    default 02:00, not at 01:00 New York for everyone."""
    sid = _linked_student(owner_engine, app_engine, keys)
    _prefs(owner_engine, sid, tz="America/Los_Angeles", hour=2)
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 17, 4, 30, tzinfo=NY))    # 01:30 in Los Angeles
    assert _mine(owner_engine, sid) == []
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 17, 5, 30, tzinfo=NY))    # 02:30 in Los Angeles
    assert [d.isoformat() for d in _mine(owner_engine, sid)] == ["2026-09-17"]  # the Los Angeles date
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 17, 6, 30, tzinfo=NY))
    assert len(_mine(owner_engine, sid)) == 1                                    # once per local date
    # A student abroad, past midnight there while it is still evening in New York.
    other = _linked_student(owner_engine, app_engine, keys)
    _prefs(owner_engine, other, tz="Asia/Jerusalem", hour=2)
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 17, 20, 0, tzinfo=NY))    # 03:00 on the 18th in Jerusalem
    assert [d.isoformat() for d in _mine(owner_engine, other)] == ["2026-09-18"]


def test_a_day_off_the_list_gets_no_night(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    _prefs(owner_engine, sid, days="1111100")                                    # weeknights only
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 19, 3, 0, tzinfo=NY))     # a Saturday
    assert _mine(owner_engine, sid) == []
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 21, 3, 0, tzinfo=NY))     # the Monday
    assert [d.isoformat() for d in _mine(owner_engine, sid)] == ["2026-09-21"]


def test_a_changed_hour_applies_to_the_next_date_with_no_job(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 17, 2, 30, tzinfo=NY))    # today's night, at 02:00
    assert len(_mine(owner_engine, sid)) == 1
    _prefs(owner_engine, sid, hour=23)
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 17, 23, 30, tzinfo=NY))   # today already has its night
    assert len(_mine(owner_engine, sid)) == 1
    jobs.enqueue_nights(app_engine, datetime(2026, 9, 18, 23, 30, tzinfo=NY))
    assert [d.isoformat() for d in _mine(owner_engine, sid)] == ["2026-09-17", "2026-09-18"]


def test_run_now_keys_on_the_students_own_date(owner_engine, app_engine, keys):
    sid = _linked_student(owner_engine, app_engine, keys)
    _prefs(owner_engine, sid, tz="Asia/Jerusalem")
    at = datetime(2026, 9, 17, 20, 0, tzinfo=NY)                                 # 03:00 on the 18th in Jerusalem
    assert jobs.request_now(app_engine, sid, at) is True
    assert [d.isoformat() for d in _mine(owner_engine, sid)] == ["2026-09-18"]
    assert jobs.request_now(app_engine, sid, at + timedelta(hours=2)) is False   # the same Jerusalem day
    prefs = jobs.run_prefs(app_engine, sid)
    assert (prefs.tz, prefs.hour, prefs.days) == ("Asia/Jerusalem", 2, "1111111")
