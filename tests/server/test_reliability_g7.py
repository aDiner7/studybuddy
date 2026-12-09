"""Gap G7 (reliability): nights that got stuck with their logs gone.

Live, against 263 clean nights: 9 runs stuck forever at 'running', 3 partials
(a connection reset, an SSL error, a NUL byte in stage_notes) and 11 "unknown
tool" refusals that were every one a door `what` the agent called flat. These
cover the four code fixes: the reaper, the NUL scrub, the download retry, and
the flattened-door-call routing.
"""
import json
import uuid

import pytest
import requests
from sqlalchemy import text
from types import SimpleNamespace

from studybuddy_server import jobs, nightly, staging, tools
from studybuddy_server.db import student_scope


@pytest.fixture(autouse=True)
def _clean_runs(owner_engine):
    """The reaper settles every open run, not one student's, so a 'running' row
    another test (any module, the DB is session-scoped) left behind would be
    reaped here and throw the counts off. Start each reaper test from an empty
    runs/jobs slate; the per-student assertions do the rest."""
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM runs"))
        c.execute(text("DELETE FROM jobs"))
    yield


def _student(owner_engine, *, state: str = "waitlist", token: bool = True) -> uuid.UUID:
    with owner_engine.begin() as c:
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email, state) VALUES (:g, 'g7@y.edu', :st) RETURNING id"),
            {"g": uuid.uuid4().hex, "st": state}).scalar_one()
        if token:
            c.execute(text("INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t)"),
                      {"s": sid, "t": b"\x01\x02token"})
    return sid


def _open_running(owner_engine, sid: uuid.UUID, *, hours_ago: float, kind: str = "nightly") -> uuid.UUID:
    with owner_engine.begin() as c:
        return c.execute(text(
            "INSERT INTO runs (student_id, kind, started_at, status) "
            "VALUES (:s, :k, now() - make_interval(mins => :m), 'running') RETURNING id"),
            {"s": sid, "k": kind, "m": int(hours_ago * 60)}).scalar_one()


def _run(owner_engine, rid: uuid.UUID) -> dict:
    with owner_engine.begin() as c:
        return dict(c.execute(text(
            "SELECT status, finished_at, failed_step, error FROM runs WHERE id = :i"), {"i": rid}).mappings().one())


def _open_jobs(owner_engine, sid: uuid.UUID) -> list[dict]:
    with owner_engine.begin() as c:
        return [dict(r) for r in c.execute(text(
            "SELECT kind, status, due_on FROM jobs WHERE student_id = :s ORDER BY created_at"),
            {"s": sid}).mappings().all()]


# --- Part 1: the reaper -----------------------------------------------------

def test_a_run_stuck_past_the_timeout_is_failed_and_retried_once(owner_engine):
    sid = _student(owner_engine)
    rid = _open_running(owner_engine, sid, hours_ago=3)
    reaped, retried = jobs.reap_stuck_runs(owner_engine)
    assert (reaped, retried) == (1, 1)
    row = _run(owner_engine, rid)
    assert row["status"] == "failed" and row["finished_at"] is not None
    assert row["failed_step"] == "stuck" and "reaped" in row["error"]
    assert [(j["kind"], j["status"]) for j in _open_jobs(owner_engine, sid)] == [("now", "queued")]
    # Reaped once: the row is 'failed' now, so a second sweep neither touches it nor queues a second retry.
    assert jobs.reap_stuck_runs(owner_engine) == (0, 0)
    assert len(_open_jobs(owner_engine, sid)) == 1


def test_a_young_run_is_left_alone(owner_engine):
    sid = _student(owner_engine)
    rid = _open_running(owner_engine, sid, hours_ago=1)      # under the 2h default
    assert jobs.reap_stuck_runs(owner_engine) == (0, 0)
    assert _run(owner_engine, rid)["status"] == "running"


def test_the_timeout_is_configurable(owner_engine):
    from datetime import timedelta
    sid = _student(owner_engine)
    _open_running(owner_engine, sid, hours_ago=1)
    assert jobs.reap_stuck_runs(owner_engine, timeout=timedelta(minutes=30)) == (1, 1)


def test_a_stuck_run_is_not_retried_when_a_job_is_already_open(owner_engine):
    """The queue reclaims a lapsed lease on its own; a second job would double the night."""
    sid = _student(owner_engine)
    rid = _open_running(owner_engine, sid, hours_ago=3)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'night', CURRENT_DATE)"), {"s": sid})
    reaped, retried = jobs.reap_stuck_runs(owner_engine)
    assert (reaped, retried) == (1, 0)
    assert _run(owner_engine, rid)["status"] == "failed"
    assert [j["kind"] for j in _open_jobs(owner_engine, sid)] == ["night"]   # no 'now' added


def test_a_queued_ingest_does_not_hold_back_the_nights_retry(owner_engine):
    """An ingest re-reads the listing and never runs the night, so it is no reason to skip the night's retry."""
    sid = _student(owner_engine)
    _open_running(owner_engine, sid, hours_ago=3)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on) VALUES (:s, 'ingest', CURRENT_DATE)"), {"s": sid})
    assert jobs.reap_stuck_runs(owner_engine) == (1, 1)
    assert sorted(j["kind"] for j in _open_jobs(owner_engine, sid)) == ["ingest", "now"]


def test_a_stuck_ingest_run_is_failed_but_never_retried_as_a_night(owner_engine):
    sid = _student(owner_engine)
    _open_running(owner_engine, sid, hours_ago=3, kind="ingest")
    assert jobs.reap_stuck_runs(owner_engine) == (1, 0)


def test_a_stuck_run_is_not_retried_for_a_student_with_no_way_in(owner_engine):
    sid = _student(owner_engine, token=False)               # no token and no extension listing
    rid = _open_running(owner_engine, sid, hours_ago=3)
    assert jobs.reap_stuck_runs(owner_engine) == (1, 0)
    assert _run(owner_engine, rid)["status"] == "failed"
    assert _open_jobs(owner_engine, sid) == []


def test_a_deleted_students_stuck_run_is_closed_but_never_retried(owner_engine):
    sid = _student(owner_engine, state="deleted")
    _open_running(owner_engine, sid, hours_ago=3)
    assert jobs.reap_stuck_runs(owner_engine) == (1, 0)
    assert _open_jobs(owner_engine, sid) == []


def test_a_stuck_connector_run_is_closed_but_not_retried(owner_engine):
    """A connector run is the student's own agent mid-call; re-queuing a night for it is wrong."""
    sid = _student(owner_engine)
    _open_running(owner_engine, sid, hours_ago=3, kind="connector")
    assert jobs.reap_stuck_runs(owner_engine) == (1, 0)
    assert _open_jobs(owner_engine, sid) == []


def test_a_stuck_run_a_later_run_already_finished_is_not_retried(owner_engine):
    """A crash on attempt one leaves a 'running' row; attempt two finishes in a
    fresh row. The night is done, so the dead row is closed without a re-run
    (G7 finding 3: re-queuing on the dead row alone runs a good night twice)."""
    sid = _student(owner_engine)
    stuck = _open_running(owner_engine, sid, hours_ago=3)
    with owner_engine.begin() as c:                      # the retry that succeeded, a newer row
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status) "
                       "VALUES (:s, 'nightly', now() - make_interval(mins => 150), now(), 'ok')"), {"s": sid})
    assert jobs.reap_stuck_runs(owner_engine) == (1, 0)
    assert _run(owner_engine, stuck)["status"] == "failed"
    assert _open_jobs(owner_engine, sid) == []


def test_a_successful_connector_run_does_not_count_as_the_night_being_done(owner_engine):
    """report_run writes a 'connector' run of status 'ok': the student's agent
    reporting its own work, not the night's ingest. It must not suppress the
    recovery of a crashed nightly (Codex review 2)."""
    sid = _student(owner_engine)
    stuck = _open_running(owner_engine, sid, hours_ago=3)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status) "
                       "VALUES (:s, 'connector', now() - make_interval(mins => 30), now(), 'ok')"), {"s": sid})
    assert jobs.reap_stuck_runs(owner_engine) == (1, 1)
    assert _run(owner_engine, stuck)["status"] == "failed"
    assert [(j["kind"], j["status"]) for j in _open_jobs(owner_engine, sid)] == [("now", "queued")]


def test_a_stuck_run_on_an_exhausted_job_is_recovered(owner_engine):
    """A job that died on its last attempt sits 'running' with a lapsed lease
    until claim_job fails it; that dead row must not hide the night from the one
    recovery (G7 finding 1)."""
    sid = _student(owner_engine)
    _open_running(owner_engine, sid, hours_ago=3)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status, attempts, max_attempts, lease_until) "
                       "VALUES (:s, 'night', CURRENT_DATE, 'running', 3, 3, now() - make_interval(hours => 1))"),
                  {"s": sid})
    assert jobs.reap_stuck_runs(owner_engine) == (1, 1)
    assert [j["kind"] for j in _open_jobs(owner_engine, sid)] == ["night", "now"]


def test_a_stuck_run_with_a_reclaimable_job_is_not_retried(owner_engine):
    """A running job with an attempt still left will be reclaimed and run by the
    queue, so the reaper leaves the recovery to it."""
    sid = _student(owner_engine)
    _open_running(owner_engine, sid, hours_ago=3)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status, attempts, max_attempts, lease_until) "
                       "VALUES (:s, 'night', CURRENT_DATE, 'running', 1, 3, now() - make_interval(hours => 1))"),
                  {"s": sid})
    assert jobs.reap_stuck_runs(owner_engine) == (1, 0)
    assert [j["kind"] for j in _open_jobs(owner_engine, sid)] == ["night"]


def test_an_exhausted_now_job_today_is_not_forced_a_fourth_time(owner_engine):
    """A 'now' job that already failed its three attempts today has spent the
    day's budget; the reaper closes the stuck run but does not force a fourth
    try the same day (ON CONFLICT drops it). The next scheduled night recovers
    it. Deliberate, per migration 0026 / Codex pass W (Codex review 3)."""
    from datetime import datetime
    sid = _student(owner_engine)
    rid = _open_running(owner_engine, sid, hours_ago=3)
    due = jobs.due_on(datetime.now(tz=jobs.CAMPUS))     # the same key the reaper's retry would conflict on
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO jobs (student_id, kind, due_on, status, attempts, max_attempts) "
                       "VALUES (:s, 'now', :d, 'failed', 3, 3)"), {"s": sid, "d": due})
    reaped, retried = jobs.reap_stuck_runs(owner_engine)
    assert (reaped, retried) == (1, 0)
    assert _run(owner_engine, rid)["status"] == "failed"
    assert [(j["kind"], j["status"]) for j in _open_jobs(owner_engine, sid)] == [("now", "failed")]


# --- Part 2: the NUL scrub --------------------------------------------------

def test_close_run_strips_nul_and_still_closes(owner_engine, app_engine):
    sid = _student(owner_engine)
    rid = nightly._open_run(app_engine, sid)
    r = nightly.NightResult(run_id=rid, status="partial", failed_step="stage_notes\x00",
                            changes=["Baseline\x00set"], notes=["chapter 1 read\x00\x00"])
    nightly._close_run(app_engine, sid, r, "RuntimeError: a NUL\x00 in the text")
    row = _run(owner_engine, rid)
    assert row["status"] == "partial" and row["finished_at"] is not None
    assert "\x00" not in json.dumps(row["error"]) and "\x00" not in (row["failed_step"] or "")
    with student_scope(app_engine, sid) as c:
        changes = c.execute(text("SELECT changes FROM runs WHERE id = :i"), {"i": rid}).scalar_one()
    assert changes == ["Baselineset", "chapter 1 read"]


def test_brief_json_removes_nul_and_postgres_takes_it(app_engine):
    brief = {"course": "BIO", "chapter": "Ch 1", "materials": [{"name": "s.pdf", "text": "alpha\x00beta"}]}
    cleaned = staging._brief_json(brief)
    assert "\x00" not in cleaned and "\\u0000" not in cleaned
    with app_engine.connect() as c:
        got = c.execute(text("SELECT (CAST(:b AS jsonb))->'materials'->0->>'text'"), {"b": cleaned}).scalar()
        assert got == "alphabeta"
        # The unscrubbed brief is exactly what failed live: jsonb refuses the NUL.
        with pytest.raises(Exception):
            c.execute(text("SELECT CAST(:b AS jsonb)"), {"b": json.dumps(brief)})


# --- Part 3: the download retry ---------------------------------------------

class _Resp:
    def __init__(self, chunks=(b"hello",)):
        self._chunks = chunks

    def raise_for_status(self):
        pass

    def iter_content(self, _n):
        return iter(self._chunks)

    def close(self):
        pass


def _client(get):
    return SimpleNamespace(session=SimpleNamespace(get=get))


def test_download_retries_a_transient_error_then_succeeds(monkeypatch):
    monkeypatch.setattr(staging.time, "sleep", lambda *_: None)
    calls = []

    def get(url, **kw):
        calls.append(url)
        if len(calls) < 3:
            raise requests.exceptions.ConnectionError("connection reset by peer")
        return _Resp()
    assert staging._download(_client(get), "http://canvas/file") == b"hello"
    assert len(calls) == 3


def test_download_gives_up_after_its_tries(monkeypatch):
    monkeypatch.setattr(staging.time, "sleep", lambda *_: None)
    calls = []

    def get(url, **kw):
        calls.append(url)
        raise requests.exceptions.SSLError("tls handshake failed")
    with pytest.raises(staging.DownloadFailed):
        staging._download(_client(get), "http://canvas/file")
    assert len(calls) == staging.DOWNLOAD_TRIES


def test_download_does_not_retry_a_real_http_error(monkeypatch):
    monkeypatch.setattr(staging.time, "sleep", lambda *_: None)
    calls = []

    class Resp(_Resp):
        def raise_for_status(self):
            raise requests.exceptions.HTTPError("404 Not Found")

    def get(url, **kw):
        calls.append(url)
        return Resp()
    with pytest.raises(requests.exceptions.HTTPError):
        staging._download(_client(get), "http://canvas/file")
    assert len(calls) == 1              # a 404 is a 404, not a blip to retry


# --- Part 4: a door operation called as a tool of its own -------------------

def test_a_flattened_door_read_runs_through_its_door(owner_engine, app_engine):
    sid = _student(owner_engine)
    # "hidden_courses" is a studybuddy_read `what`, not a tool; called flat it used to be "unknown tool".
    assert tools.call(app_engine, sid, "hidden_courses", {}) == []


def test_a_flattened_syllabus_extract_reaches_its_door_not_unknown_tool(owner_engine, app_engine):
    sid = _student(owner_engine)
    with pytest.raises(tools.ToolError) as e:
        tools.call(app_engine, sid, "syllabus_extract", {})   # bad args: it should reach validation, not refuse the name
    assert e.value.logged != "unknown tool" and "unknown tool" not in str(e.value)


def test_a_genuinely_unknown_tool_is_still_unknown(owner_engine, app_engine):
    sid = _student(owner_engine)
    with pytest.raises(tools.ToolError) as e:
        tools.call(app_engine, sid, "jane@example.edu do this", {})
    assert e.value.logged == "unknown tool"
