"""The 07:00 check: one line per student whose night went wrong or did not
happen, nothing for a clean night, sent when there is a URL."""
import base64
import os
import uuid
from datetime import datetime, timedelta
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from studybuddy_server import alert, crypto, scheduler
from studybuddy_server.canvas_link import link_canvas

NY = ZoneInfo("America/New_York")
KEYS = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())


def _student(owner_engine, app_engine, email, state="waitlist", linked=True):
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email, state) VALUES (:g, :e, :st) RETURNING id"),
                        {"g": uuid.uuid4().hex, "e": email, "st": state}).scalar_one()
    if linked:
        link_canvas(app_engine, KEYS, sid, "yu", "1~abc", prove=lambda o, t: "4242")
    return sid


def _run(owner_engine, sid, status, failed_step=None, error=None, finished=True, started=None):
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, failed_step, error) "
                       "VALUES (:s, 'nightly', :st, :fin, :status, :step, :err)"),
                  {"s": sid, "st": started or datetime.now(NY).replace(hour=1, minute=5),
                   "fin": (started or datetime.now(NY).replace(hour=1, minute=30)) if finished else None,
                   "status": status, "step": failed_step, "err": error})


def test_every_kind_of_bad_night_is_one_line(owner_engine, app_engine):
    tag = uuid.uuid4().hex[:6]
    ok = _student(owner_engine, app_engine, f"ok-{tag}@y.edu")
    failed = _student(owner_engine, app_engine, f"failed-{tag}@y.edu")
    partial = _student(owner_engine, app_engine, f"partial-{tag}@y.edu")
    open_ = _student(owner_engine, app_engine, f"open-{tag}@y.edu")
    missing = _student(owner_engine, app_engine, f"missing-{tag}@y.edu")
    _student(owner_engine, app_engine, f"expired-{tag}@y.edu", state="expired")
    _student(owner_engine, app_engine, f"unlinked-{tag}@y.edu", linked=False)
    _run(owner_engine, ok, "ok")
    # The messages carry letters past f, which a hex id never holds: the
    # leak check below cannot collide with a student id (2026-09-17: an id
    # of 5a92e401 failed the old `"401" not in` assertion on a clean run).
    _run(owner_engine, failed, "failed", "ingest", "CanvasAuthError: 401 token-tail-zq")
    _run(owner_engine, partial, "partial", "extract", "RuntimeError: canvas 500 upstream-zq")
    _run(owner_engine, open_, "running", finished=False)
    _run(owner_engine, missing, "ok", started=datetime.now(NY) - timedelta(days=1))   # yesterday's, not tonight's
    report = alert.check(owner_engine, now=datetime.now(NY).replace(hour=7))
    ids = {str(s)[:8] for s in (failed, partial, open_, missing)}
    mine = [ln for ln in report.lines if any(i in ln for i in ids)]
    assert len(mine) == 4
    assert any(f"student {str(failed)[:8]}" in ln and "failed at ingest (CanvasAuthError)" in ln for ln in mine)
    assert any(f"student {str(partial)[:8]}" in ln and "partial at extract" in ln for ln in mine)
    assert any(f"student {str(open_)[:8]}" in ln and "still open" in ln for ln in mine)
    assert any(f"student {str(missing)[:8]}" in ln and "no nightly run since 00:00" in ln for ln in mine)
    assert not any(str(ok)[:8] in ln for ln in mine)
    assert not report.ok and "problem(s)" in report.text()
    # Codex pass B: nothing identifying and no exception text leaves for the webhook.
    assert "@" not in report.text() and "-zq" not in report.text()


def test_sending_needs_a_url_and_is_quiet_when_clean(monkeypatch):
    posts = []
    fake = lambda url, **kw: posts.append((url, kw)) or SimpleNamespace(status_code=200)
    assert alert.send("hello", url="https://ntfy.sh/topic", post=fake) is True
    assert posts[0][0] == "https://ntfy.sh/topic" and posts[0][1]["content"] == b"hello"
    assert posts[0][1]["headers"]["Priority"] == "high"
    monkeypatch.delenv("STUDYBUDDY_ALERT_URL", raising=False)
    assert alert.send("hello", post=fake) is False and len(posts) == 1
    bad = lambda url, **kw: SimpleNamespace(status_code=500)
    assert alert.send("hello", url="https://x", post=bad) is False
    monkeypatch.setenv("STUDYBUDDY_HEARTBEAT_URL", "https://hc-ping.com/abc")
    assert alert.heartbeat(post=lambda url, timeout: SimpleNamespace(status_code=200)) is True
    monkeypatch.delenv("STUDYBUDDY_HEARTBEAT_URL")
    assert alert.heartbeat(post=fake) is False


def test_run_check_sends_only_when_something_is_wrong(owner_engine, app_engine, monkeypatch):
    monkeypatch.setenv("STUDYBUDDY_ALERT_URL", "https://ntfy.sh/studybuddy")
    sent = []
    fake = lambda url, **kw: sent.append(kw["content"].decode()) or SimpleNamespace(status_code=200)
    tag = uuid.uuid4().hex[:6]
    sid = _student(owner_engine, app_engine, f"bad-{tag}@y.edu")
    _run(owner_engine, sid, "failed", "token", "TokenRotationError")
    report = alert.run_check(owner_engine, now=datetime.now(NY).replace(hour=7), post=fake)
    assert not report.ok and sent and str(sid)[:8] in sent[0] and "StudyBuddy night" in sent[0]
    assert f"bad-{tag}" not in sent[0]


def _work(owner_engine, sid, n, status="queued", age_hours=48, claimed_until=None):
    with owner_engine.begin() as c:
        for _ in range(n):
            c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status, "
                           "created_at, claimed_until) VALUES (:s, 'notes', :h, 't', '{}', :st, :at, :cu)"),
                      {"s": sid, "h": uuid.uuid4().hex, "st": status,
                       "at": datetime.now(NY) - timedelta(hours=age_hours), "cu": claimed_until})


def _token(owner_engine, sid, last_used):
    with owner_engine.begin() as c:
        client = uuid.uuid4().hex
        c.execute(text("INSERT INTO oauth_clients (client_id, redirect_uris) VALUES (:c, '[]')"), {"c": client})
        c.execute(text("INSERT INTO connector_tokens (token_hash, student_id, client_id, kind, family, expires_at, "
                       "last_used) VALUES (:h, :s, :c, 'access', :f, :e, :u)"),
                  {"h": uuid.uuid4().hex, "s": sid, "c": client, "f": uuid.uuid4(),
                   "e": datetime.now(NY) + timedelta(days=30), "u": last_used})


def _mine(report, sid):
    return [ln for ln in report.lines if str(sid)[:8] in ln]


def test_a_quiet_agent_is_a_line_that_says_why(owner_engine, app_engine):
    """student H and student U, 2026-09-17: every night ran ok and nothing was
    written, because one agent had never called StudyBuddy and the other had
    stopped two days before. The night's check saw neither."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)
    never_connected = _student(owner_engine, app_engine, f"a-{tag}@y.edu", state="active")
    never_used = _student(owner_engine, app_engine, f"b-{tag}@y.edu", state="active")
    gone_quiet = _student(owner_engine, app_engine, f"c-{tag}@y.edu", state="active")
    working = _student(owner_engine, app_engine, f"d-{tag}@y.edu", state="active")
    fresh = _student(owner_engine, app_engine, f"e-{tag}@y.edu", state="active")
    for sid in (never_connected, never_used, gone_quiet, working, fresh):
        _run(owner_engine, sid, "ok")
    # _work ages from the real clock, the check runs at `now` (07:00 today): age from `now`, or the
    # 48h default lands inside the 36h window on any afternoon (red every evening until 2026-09-17).
    def age(hours: float) -> float:
        return (datetime.now(NY) - (now - timedelta(hours=hours))).total_seconds() / 3600
    _work(owner_engine, never_connected, 3, age_hours=age(48))
    _work(owner_engine, never_used, 19, age_hours=age(48))
    _token(owner_engine, never_used, None)
    _work(owner_engine, gone_quiet, 10, age_hours=age(48))
    _work(owner_engine, gone_quiet, 4, status="claimed", claimed_until=now - timedelta(hours=30), age_hours=age(48))
    _token(owner_engine, gone_quiet, now - timedelta(hours=60))
    _ran(owner_engine, gone_quiet, now - timedelta(hours=60))
    _work(owner_engine, working, 5, age_hours=age(48))
    _token(owner_engine, working, now - timedelta(hours=5))
    _ran(owner_engine, working, now - timedelta(hours=5))
    _work(owner_engine, fresh, 7, age_hours=age(3))     # staged last night: the agent has not had its turn
    report = alert.check(owner_engine, now=now)
    assert "3 item(s) waiting" in _mine(report, never_connected)[0] and "no agent connected" in _mine(report, never_connected)[0]
    assert "19 item(s) waiting" in _mine(report, never_used)[0] and "never used" in _mine(report, never_used)[0]
    quiet = _mine(report, gone_quiet)[0]
    assert "14 item(s) waiting" in quiet and "no run for 60h" in quiet and "4 claimed and abandoned" in quiet
    assert _mine(report, working) == [] and _mine(report, fresh) == []
    assert "@" not in report.text()


def test_an_agent_that_skips_for_the_ai_policy_is_a_line_once(owner_engine, app_engine):
    """student U's agent, 2026-09-15: two FIN-2221 drafts skipped for the course's
    AI prohibition, which the policy decision says it must not do. The
    reason's text stays in StudyBuddy; the alert carries a count."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)
    sid = _student(owner_engine, app_engine, f"p-{tag}@y.edu", state="active")
    old = _student(owner_engine, app_engine, f"q-{tag}@y.edu", state="active")
    for s in (sid, old):
        _run(owner_engine, s, "ok")
    skipped = {"skipped": {"a": "Course policy prohibits generative AI. Not drafted.",
                           "b": "Same generative-AI prohibition.", "c": "needs a login only the student has"}}
    with owner_engine.begin() as c:
        for s, at in ((sid, now - timedelta(hours=6)), (old, now - timedelta(hours=40))):
            c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, changes) "
                           "VALUES (:s, 'connector', :at, :at, 'ok', :ch)"),
                      {"s": s, "at": at, "ch": __import__("json").dumps(skipped)})
    report = alert.check(owner_engine, now=now)
    line = _mine(report, sid)[0]
    assert "skipped 2 item(s) citing the AI policy" in line and "prohibit" not in line
    assert _mine(report, old) == [], "yesterday's alert is not sent again"


def test_a_course_still_unread_after_two_nights_is_a_line_once(owner_engine, app_engine):
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)

    def enrolled(email, age_hours, no_syllabus=False):
        sid = _student(owner_engine, app_engine, email, state="active")
        _run(owner_engine, sid, "ok")
        with owner_engine.begin() as c:
            uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
            c.execute(text("UPDATE students SET created_at = :at WHERE id = :s"),
                      {"at": now - timedelta(hours=age_hours), "s": sid})
            for _ in range(2):
                co = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                    "VALUES (:u, :cid, 'X-1', 'x') RETURNING id"),
                               {"u": uni, "cid": 500000 + uuid.uuid4().int % 400000}).scalar_one()
                c.execute(text("INSERT INTO enrolments (student_id, course_id, no_syllabus) VALUES (:s, :c, :n)"),
                          {"s": sid, "c": co, "n": no_syllabus})
        return sid
    two_nights = enrolled(f"t-{tag}@y.edu", 55)
    first_night = enrolled(f"f-{tag}@y.edu", 12)
    long_ago = enrolled(f"l-{tag}@y.edu", 200)
    said_none = enrolled(f"n-{tag}@y.edu", 55, no_syllabus=True)
    report = alert.check(owner_engine, now=now)
    assert "2 course(s) with no syllabus read" in _mine(report, two_nights)[0]
    assert _mine(report, first_night) == [] and _mine(report, long_ago) == [] and _mine(report, said_none) == []


def test_the_alert_address_never_reaches_the_log():
    """httpx logs every request's full URL at INFO, and the worker logs at
    INFO: each alert sent wrote the ntfy topic, which is the only secret the
    topic has, into Fly's logs and into a terminal (2026-09-17)."""
    import logging
    # Its own level, not the effective one: the worker sets the root to INFO.
    assert logging.getLogger("httpx").level >= logging.WARNING


def test_a_backup_that_has_not_succeeded_is_a_line(owner_engine, monkeypatch):
    """2026-09-17: the R2 endpoint secret held a placeholder, so every backup
    died at its first step and the only trace was an ERROR in a log nobody
    reads. A success is a row in clock_marks; the morning check says when the
    newest one is missing. Silent where backups were never set up."""
    from datetime import date
    now = datetime(2031, 5, 10, 7, 0, tzinfo=NY)

    def lines():
        return [ln for ln in alert.check(owner_engine, now=now).lines if ln.startswith("backup:")]

    def mark(day):
        assert scheduler.claim_day(owner_engine, "backup_ok", day)
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM clock_marks WHERE name = 'backup_ok'"))
    monkeypatch.delenv("STUDYBUDDY_BACKUP_KEY", raising=False)
    monkeypatch.delenv("STUDYBUDDY_R2_BUCKET", raising=False)
    assert lines() == [], "no backup was ever configured here: not this check's business"
    monkeypatch.setenv("STUDYBUDDY_BACKUP_KEY", "k")
    monkeypatch.setenv("STUDYBUDDY_R2_BUCKET", "b")
    assert len(lines()) == 1 and "never" in lines()[0]
    mark(date(2031, 5, 8))
    assert len(lines()) == 1 and "2031-05-08" in lines()[0]
    mark(date(2031, 5, 10))
    assert lines() == [], "this morning's backup is there"
    early = alert.check(owner_engine, now=datetime(2031, 5, 11, 2, 0, tzinfo=NY)).lines
    assert not [ln for ln in early if ln.startswith("backup:")], "before 04:00 yesterday's is the newest there can be"


def _calls(owner_engine, sid, tool, n=1, error=None, item=None, hours_ago=5):
    with owner_engine.begin() as c:
        for _ in range(n):
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok, error, item_id) "
                           "VALUES (:s, :at, :t, :ok, :e, :i)"),
                      {"s": sid, "at": datetime.now(NY).replace(hour=7) - timedelta(hours=hours_ago), "t": tool,
                       "ok": error is None, "e": error, "i": item})


def test_an_agent_that_ran_and_failed_is_a_line_with_counts_and_no_words(owner_engine, app_engine):
    """tasks/agent-call-log-plan.md: a refused submit, a run that claimed and
    wrote nothing, and a night with no report_run all read as a good night."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)
    refused = _student(owner_engine, app_engine, f"r-{tag}@y.edu", state="active")
    idle = _student(owner_engine, app_engine, f"i-{tag}@y.edu", state="active")
    unclosed = _student(owner_engine, app_engine, f"u-{tag}@y.edu", state="active")
    clean = _student(owner_engine, app_engine, f"k-{tag}@y.edu", state="active")
    for sid in (refused, idle, unclosed, clean):
        _run(owner_engine, sid, "ok")
        _token(owner_engine, sid, now - timedelta(hours=5))
    _work(owner_engine, refused, 2)
    _calls(owner_engine, refused, "submit_notes", 3, error="invalid arguments: notes_markdown: no SECRETWORD takeaway")
    _calls(owner_engine, refused, "submit_draft", 1, error="no such item")
    _work(owner_engine, idle, 5)
    _calls(owner_engine, idle, "list_work")
    _calls(owner_engine, idle, "get_item", 5)
    _calls(owner_engine, unclosed, "submit_notes", 2)
    for sid in (clean,):
        _calls(owner_engine, sid, "submit_notes", 2)
        _calls(owner_engine, sid, "submit_notes", 1, error="refused once", hours_ago=30)      # yesterday's, told then
        with owner_engine.begin() as c:
            c.execute(text("INSERT INTO runs (student_id, kind, started_at, finished_at, status, changes) "
                           "VALUES (:s, 'connector', :at, :at, 'ok', '{}')"), {"s": sid, "at": now - timedelta(hours=4)})
    report = alert.check(owner_engine, now=now)
    (line,) = [ln for ln in _mine(report, refused) if "agent refused" in ln]
    assert "agent refused 4 call(s) (submit_notes 3, submit_draft 1)" in line
    assert any("called 6 time(s) and wrote nothing, 5 item(s) waiting" in ln for ln in _mine(report, idle))
    assert any("wrote work and never called report_run" in ln for ln in _mine(report, unclosed))
    assert _mine(report, clean) == []
    assert "SECRETWORD" not in report.text() and "@" not in report.text()


def test_the_call_lines_leave_out_an_evening_agent_and_a_refusal_it_fixed(owner_engine, app_engine):
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)
    evening = _student(owner_engine, app_engine, f"v-{tag}@y.edu", state="active")
    fixed = _student(owner_engine, app_engine, f"f-{tag}@y.edu", state="active")
    again = _student(owner_engine, app_engine, f"g-{tag}@y.edu", state="active")
    for sid in (evening, fixed, again):
        _run(owner_engine, sid, "ok")
        _token(owner_engine, sid, now - timedelta(hours=5))
    _calls(owner_engine, evening, "list_work", hours_ago=9)          # 22:00, an empty queue
    _work(owner_engine, evening, 5,                                  # staged at 01:00: tonight's (_work ages from the real clock)
          age_hours=(datetime.now(NY) - now.replace(hour=1)).total_seconds() / 3600)
    for sid, sub_hours in ((fixed, 4), (again, 200)):                # resubmitted after the refusal; or only last week
        _work(owner_engine, sid, 1, status="done")
        with owner_engine.begin() as c:
            item = c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": sid}).scalar_one()
            c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, created_at) "
                           "VALUES (:s, :i, 'notes', 1, 'h', 'x', :at)"),
                      {"s": sid, "i": item, "at": now - timedelta(hours=sub_hours)})
        _calls(owner_engine, sid, "submit_notes", error="refused", item=item, hours_ago=5)
    report = alert.check(owner_engine, now=now)
    assert _mine(report, evening) == [] and _mine(report, fixed) == []
    assert any("agent refused 1 call(s) (submit_notes 1)" in ln for ln in _mine(report, again))


def test_a_read_after_staging_is_not_a_failed_night(owner_engine, app_engine):
    """The agent found an empty queue at 00:59, work was staged at 01:00, and
    a get_grades at 01:05 made the staged work look like work it had ignored."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)
    sid = _student(owner_engine, app_engine, f"s-{tag}@y.edu", state="active")
    _run(owner_engine, sid, "ok")
    _token(owner_engine, sid, now - timedelta(hours=5))
    _calls(owner_engine, sid, "list_work", hours_ago=7)
    staged = (datetime.now(NY) - now.replace(hour=1)).total_seconds() / 3600      # _work ages from the real clock
    _work(owner_engine, sid, 5, age_hours=staged)
    _calls(owner_engine, sid, "get_grades", hours_ago=5)
    assert _mine(alert.check(owner_engine, now=now), sid) == []


def test_the_call_lines_failing_costs_no_other_line(owner_engine, app_engine, monkeypatch):
    from studybuddy_server import calls
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)
    sid = _student(owner_engine, app_engine, f"x-{tag}@y.edu", state="active")
    _run(owner_engine, sid, "failed", failed_step="ingest", error="boom")

    def boom(c, now):
        raise RuntimeError("the call log is down")
    monkeypatch.setattr(calls, "alert_lines", boom)
    assert _mine(alert.check(owner_engine, now=now), sid), "the night's own line still goes out"


def test_an_agent_that_runs_but_leaves_work_is_a_line_and_waitlist_counts(owner_engine, app_engine):
    """2026-10-05: Ari's agent called StudyBuddy every day and left six find_posting items it had opened, and three
    free-week (waitlist) students' queues sat; the 07:00 alert said nothing of either."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)

    def age(hours: float) -> float:
        return (datetime.now(NY) - (now - timedelta(hours=hours))).total_seconds() / 3600
    dropping = _student(owner_engine, app_engine, f"f-{tag}@y.edu", state="active")
    behind = _student(owner_engine, app_engine, f"g-{tag}@y.edu", state="active")
    free_week = _student(owner_engine, app_engine, f"h-{tag}@y.edu", state="waitlist")
    signed_up = _student(owner_engine, app_engine, f"i-{tag}@y.edu", state="waitlist")
    for sid in (dropping, behind, free_week, signed_up):
        _run(owner_engine, sid, "ok")
    _work(owner_engine, dropping, 6, status="claimed", claimed_until=now - timedelta(hours=8), age_hours=age(30))
    _token(owner_engine, dropping, now - timedelta(hours=2))
    _ran(owner_engine, dropping, now - timedelta(hours=2))
    _work(owner_engine, behind, 4, age_hours=age(80))
    _token(owner_engine, behind, now - timedelta(hours=2))
    _ran(owner_engine, behind, now - timedelta(hours=2))
    _work(owner_engine, free_week, 9, age_hours=age(48))
    _token(owner_engine, free_week, now - timedelta(hours=40))
    _ran(owner_engine, free_week, now - timedelta(hours=40))
    _work(owner_engine, signed_up, 5, age_hours=age(48))      # never connected an agent: no line, a sign-up
    report = alert.check(owner_engine, now=now)
    line = _mine(report, dropping)[0]
    assert "agent active" in line and "6 claimed and abandoned" in line and "notes" in line
    assert "4 waiting over 3 days" in _mine(report, behind)[0]
    assert "9 item(s) waiting" in _mine(report, free_week)[0] and "no run for 40h" in _mine(report, free_week)[0]
    assert _mine(report, signed_up) == []



def test_a_live_claim_and_hidden_careers_work_are_not_left_work(owner_engine, app_engine):
    """Codex, 2026-10-05: an old item claimed just now is being written, and a Careers item waits unoffered
    while Careers is off; neither is work the agent leaves."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)

    def age(hours: float) -> float:
        return (datetime.now(NY) - (now - timedelta(hours=hours))).total_seconds() / 3600
    writing = _student(owner_engine, app_engine, f"j-{tag}@y.edu", state="active")
    careers_off = _student(owner_engine, app_engine, f"k-{tag}@y.edu", state="active")
    for sid in (writing, careers_off):
        _run(owner_engine, sid, "ok")
        _token(owner_engine, sid, now - timedelta(hours=1))
        _ran(owner_engine, sid, now - timedelta(hours=1))
    _work(owner_engine, writing, 2, status="claimed", claimed_until=now + timedelta(hours=5), age_hours=age(80))
    _work(owner_engine, careers_off, 3, age_hours=age(80))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE work_items SET kind = 'find_posting' WHERE student_id = :s"), {"s": careers_off})
    report = alert.check(owner_engine, now=now)
    assert _mine(report, writing) == [] and _mine(report, careers_off) == []


@pytest.fixture
def elsewhere(owner_engine):
    """Set a student's night elsewhere for one test, then back to 02:00 New York
    every day: the night queue's tests take every linked student to run then."""
    moved = []
    yield lambda sid, *a: moved.append(sid) or _runs_at(owner_engine, sid, *a)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET run_tz = NULL, run_hour = 2, run_days = '1111111' "
                       "WHERE student_id = ANY(:k)"), {"k": moved})


def _runs_at(owner_engine, sid, zone=None, hour=2, days="1111111"):
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO preferences (student_id, run_tz, run_hour, run_days) VALUES (:s, :z, :h, :d) "
                       "ON CONFLICT (student_id) DO UPDATE SET run_tz = :z, run_hour = :h, run_days = :d"),
                  {"s": sid, "z": zone, "h": hour, "d": days})


def test_a_night_is_missing_only_once_it_was_due_on_the_students_own_clock(owner_engine, app_engine, elsewhere):
    """The night runs at each student's hour, in their zone, on their days (0042); the
    07:00 check asked every one of them for a run since midnight in New York
    (tasks/campus-timezone-plan.md, T4)."""
    tag = uuid.uuid4().hex[:6]
    seven = datetime(2026, 10, 14, 7, 0, tzinfo=NY)          # a Wednesday: 01:00 in Honolulu, 04:00 in Los Angeles
    hawaii = _student(owner_engine, app_engine, f"hawaii-{tag}@y.edu")
    elsewhere(hawaii, "Pacific/Honolulu", 2)     # its 02:00 is 08:00 here: tonight's not due yet, so last night's is asked
    _run(owner_engine, hawaii, "ok", started=datetime(2026, 10, 13, 2, 10, tzinfo=ZoneInfo("Pacific/Honolulu")))
    late = _student(owner_engine, app_engine, f"late-{tag}@y.edu")
    elsewhere(late, None, 22)                         # 22:00 New York, last night
    _run(owner_engine, late, "ok", started=datetime(2026, 10, 13, 22, 5, tzinfo=NY))
    late_missing = _student(owner_engine, app_engine, f"latemiss-{tag}@y.edu")
    elsewhere(late_missing, None, 22)
    midnight = _student(owner_engine, app_engine, f"midnight-{tag}@y.edu")
    elsewhere(midnight, None, 0)                      # tonight's ran at 00:05; last night's failure is not asked about
    _run(owner_engine, midnight, "failed", "ingest", "CanvasAuthError: x", started=datetime(2026, 10, 13, 0, 5, tzinfo=NY))
    _run(owner_engine, midnight, "ok", started=datetime(2026, 10, 14, 0, 5, tzinfo=NY))
    weekend = _student(owner_engine, app_engine, f"weekend-{tag}@y.edu")
    elsewhere(weekend, None, 2, "0000011")       # Saturdays and Sundays only
    west_ran = _student(owner_engine, app_engine, f"westran-{tag}@y.edu")
    elsewhere(west_ran, "America/Los_Angeles", 2)
    _run(owner_engine, west_ran, "ok", started=datetime(2026, 10, 14, 2, 10, tzinfo=ZoneInfo("America/Los_Angeles")))
    west_missing = _student(owner_engine, app_engine, f"westmiss-{tag}@y.edu")
    elsewhere(west_missing, "America/Los_Angeles", 2)
    # A run at 23:30 Tuesday in Los Angeles is after midnight in New York, but it is last night's there.
    _run(owner_engine, west_missing, "ok", started=datetime(2026, 10, 13, 23, 30, tzinfo=ZoneInfo("America/Los_Angeles")))
    lines = alert.check(owner_engine, now=seven).lines
    said = {s: [ln for ln in lines if str(s)[:8] in ln]
            for s in (hawaii, weekend, west_ran, west_missing, late, late_missing, midnight)}
    assert said[hawaii] == [] and said[weekend] == [] and said[west_ran] == [] and said[late] == [] and said[midnight] == [], said
    for s in (west_missing, late_missing):
        assert len(said[s]) == 1 and "no nightly run" in said[s][0], said


def _ran(owner_engine, sid, at, tool="report_run"):
    """A call the agent's run makes, at `at`: report_run by default, which the wrote-nothing line does not read."""
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok, client) VALUES (:s, :at, :t, true, 'ChatGPT')"),
                  {"s": sid, "at": at, "t": tool})


def test_a_student_opening_the_dashboard_is_not_the_agent_at_work(owner_engine, app_engine):
    """137044f7, 2026-10-15: the last run was two days back, the student opened the dashboard in ChatGPT
    that morning, and the alert called the agent active, so a scheduled task that never fired read as an
    agent leaving work. Only a run's calls (list_work, get_item, a submit, report_run) say the agent worked."""
    tag = uuid.uuid4().hex[:6]
    now = datetime.now(NY).replace(hour=7)

    def age(hours: float) -> float:
        return (datetime.now(NY) - (now - timedelta(hours=hours))).total_seconds() / 3600
    lapsed = _student(owner_engine, app_engine, f"j-{tag}@y.edu", state="waitlist")
    never_ran = _student(owner_engine, app_engine, f"k-{tag}@y.edu", state="waitlist")
    for sid in (lapsed, never_ran):
        _run(owner_engine, sid, "ok")
        _token(owner_engine, sid, now - timedelta(hours=2))            # the dashboard, drawn this morning
        _ran(owner_engine, sid, now - timedelta(hours=2), tool="page")
    _work(owner_engine, lapsed, 1, age_hours=age(80))
    _ran(owner_engine, lapsed, now - timedelta(hours=86), tool="report_run")
    _work(owner_engine, never_ran, 6, age_hours=age(48))
    with owner_engine.begin() as c:       # a report StudyBuddy refused is no run, as admin_health reads it (Codex P3)
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok, client) VALUES (:s, :at, 'report_run', false, 'ChatGPT')"),
                  {"s": never_ran, "at": now - timedelta(hours=2)})
    report = alert.check(owner_engine, now=now)
    line = _mine(report, lapsed)[0]
    assert "agent active" not in line and "no run for 86h" in line and "not firing" in line
    line = _mine(report, never_ran)[0]
    assert "agent active" not in line and "never run" in line
