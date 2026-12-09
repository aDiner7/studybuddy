"""G2 activation (2026-10-22): a default nightly hour for everyone set up, a
first artifact kicked off while the student is still in setup, a one-click
schedule link in the night-not-scheduled email, and an activation number on
the admin dashboard."""
from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from studybuddy_server import auth, jobs, onboarding, outbox
from studybuddy_server import admin as admin_view
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_admin import _client as _admin_client
from tests.server.test_billing import LINK, _settings, _student


def _app_client(migrated_db, app_engine, billing_engine) -> TestClient:
    return TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine,
                                      billing=billing_engine, **LINK,
                                      verify=lambda c, u: auth.GoogleIdentity("x", "x@y.edu", "x"))),
                      follow_redirects=False)


# --------------------------------------------------------------- Part 1: default schedule

def test_default_schedule_fills_a_missing_row_and_never_overrides(owner_engine, app_engine, two_students):
    a, b = two_students
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM preferences WHERE student_id = :s"), {"s": a})   # a legacy, row-less account
        c.execute(text("UPDATE preferences SET run_hour = 5 WHERE student_id = :s"), {"s": b})
    jobs.ensure_default_schedule(app_engine, a)
    jobs.ensure_default_schedule(app_engine, b)
    with owner_engine.connect() as c:
        got = dict(c.execute(text("SELECT student_id, run_hour FROM preferences WHERE student_id = ANY(:ids)"),
                             {"ids": [a, b]}).all())
    assert got[a] == jobs.DEFAULT_NIGHT_HOUR, "a row is created at the default hour, so no one stays unscheduled"
    assert got[b] == 5, "a chosen hour is never overridden"


def test_a_default_hour_account_is_enqueued(owner_engine, app_engine):
    """The point of the default: the night's job is queued for an account that
    chose no hour. The default hour is 2; at 03:00 its own night is due."""
    sid = _student(owner_engine, f"d{uuid.uuid4().hex[:6]}@y.edu")
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_token = EXCLUDED.canvas_token"),
                  {"s": sid, "t": b"tok"})
    at_three = datetime(2026, 9, 14, 3, 30, tzinfo=jobs.CAMPUS)      # a Monday, past the default hour
    jobs.enqueue_nights(app_engine, at_three)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s AND kind = 'night'"),
                         {"s": sid}).scalar() == 1


# --------------------------------------------------------------- Part 2: first artifact

def test_opening_says_whether_the_first_artifact_is_ready():
    assert "Your first notes are ready" in onboarding.opening(True)
    assert "getting your first notes ready" in onboarding.opening(False)


def test_a_first_call_queues_the_first_artifact(owner_engine, app_engine, migrated_db):
    """The agent's first connect kicks off a run so the first artifact is on
    its way during setup (calls.ON_CONNECTED -> request_now), backgrounded.
    Driven through the real connector dance: whoami's first call fires it."""
    from tests.server.test_connector import _connect, _settings as _conn_settings, _sign_in, _tool
    email = f"f{uuid.uuid4().hex[:6]}@y.edu"
    cl = TestClient(create_app(Deps(settings=_conn_settings(migrated_db["app"]), engine=app_engine,
                                    prove=lambda o, t: "4242", courses=lambda o, t, u: [],
                                    verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, email, "x"))),
                    follow_redirects=False)
    _sign_in(cl)
    with owner_engine.begin() as c:
        sid = c.execute(text("SELECT id FROM students WHERE email = :e ORDER BY created_at DESC LIMIT 1"),
                        {"e": email}).scalar_one()
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_token = EXCLUDED.canvas_token"),
                  {"s": sid, "t": b"tok"})
    _, tok = _connect(cl)
    _tool(cl, tok["access_token"], "whoami")
    # The kickoff is a daemon thread; give it a moment to queue the run.
    for _ in range(60):
        with owner_engine.connect() as c:
            if c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s AND kind = 'now'"), {"s": sid}).scalar():
                break
        time.sleep(0.05)
    else:
        raise AssertionError("the first call did not queue a first-artifact run")


# --------------------------------------------------------------- Part 3: one-click schedule link

def test_one_click_schedule_link_schedules_once(owner_engine, app_engine, billing_engine, migrated_db):
    sid = _student(owner_engine, f"n{uuid.uuid4().hex[:6]}@y.edu")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET run_hour = 9, run_days = '1000000' WHERE student_id = :s"), {"s": sid})
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_token = EXCLUDED.canvas_token"),
                  {"s": sid, "t": b"tok"})
    cl = _app_client(migrated_db, app_engine, billing_engine)
    exp = int(time.time()) + 3600
    tok = outbox.schedule_token("csrf-secret", sid, exp)

    # A forged token is refused, and nothing changes.
    assert cl.post("/email/schedule", data={"s": str(sid), "t": "0" * 32, "exp": str(exp)}).status_code == 400
    # An expired link is refused on the GET too.
    old = int(time.time()) - 10
    assert cl.get(f"/email/schedule?s={sid}&exp={old}&t={outbox.schedule_token('csrf-secret', sid, old)}").status_code == 400
    # The GET shows a confirm page; it changes nothing (safe against a prefetch).
    page = cl.get(f"/email/schedule?s={sid}&exp={exp}&t={tok}")
    assert page.status_code == 200 and "Schedule overnight runs" in page.text
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT run_hour FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() == 9

    # The POST schedules the default hour, every night, and queues a run.
    assert cl.post("/email/schedule", data={"s": str(sid), "t": tok, "exp": str(exp)}).status_code == 200
    with owner_engine.connect() as c:
        hour, days = c.execute(text("SELECT run_hour, run_days FROM preferences WHERE student_id = :s"), {"s": sid}).one()
        assert (hour, days) == (jobs.DEFAULT_NIGHT_HOUR, "1111111")
        assert c.execute(text("SELECT count(*) FROM email_actions WHERE student_id = :s AND kind = 'night_schedule'"),
                         {"s": sid}).scalar() == 1
        assert c.execute(text("SELECT count(*) FROM jobs WHERE student_id = :s AND kind = 'now'"), {"s": sid}).scalar() == 1

    # Single-use: a second press changes nothing.
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET run_hour = 7 WHERE student_id = :s"), {"s": sid})
    assert cl.post("/email/schedule", data={"s": str(sid), "t": tok, "exp": str(exp)}).status_code == 200
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT run_hour FROM preferences WHERE student_id = :s"), {"s": sid}).scalar() == 7


def test_the_night_email_carries_the_one_click_link(owner_engine):
    """The link is signed for this student and this base URL, so /email/schedule accepts it."""
    sid = _student(owner_engine, f"m{uuid.uuid4().hex[:6]}@y.edu")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET name = 'Dana Levi' WHERE id = :s"), {"s": sid})
        r = c.execute(text("SELECT s.id, s.email, s.name, p.agent, p.agent_name, "
                           "coalesce(p.run_hour, 2) AS run_hour, 'America/New_York' AS run_tz, 0 AS waiting "
                           "FROM students s LEFT JOIN preferences p ON p.student_id = s.id WHERE s.id = :s"),
                      {"s": sid}).one()
    stop = outbox.stop_link("https://studybuddy.test", "secret", sid)
    schedule = outbox.schedule_link("https://studybuddy.test", "secret", sid, int(time.time()) + outbox.SCHEDULE_TTL)
    subject, body = outbox.night_email(r, "https://studybuddy.test", stop, schedule)
    assert "Dana" in body and schedule in body and "paste" not in body
    assert "in one click" in body


# --------------------------------------------------------------- Part 4: activation metric

def _activation(engine: Engine, days: int, now: datetime) -> tuple[int, int]:
    with shared_scope(engine) as c:
        r = c.execute(text("SELECT signups, activated FROM admin_activation(:d, :n)"),
                      {"d": days, "n": now}).one()
    return r.signups, r.activated


def test_activation_counts_a_first_artifact_within_24h(owner_engine, billing_engine):
    """A historical window, so the shared cluster's other accounts (all 'now')
    fall outside it and the count is exact for this cohort."""
    when = datetime(2023, 5, 15, 8, 0, tzinfo=timezone.utc)
    asof = datetime(2023, 5, 16, 12, 0, tzinfo=timezone.utc)
    base = _activation(billing_engine, 2, asof)
    ids = []
    with owner_engine.begin() as c:
        for i in range(2):
            sid = c.execute(text("INSERT INTO students (google_sub, email, created_at) VALUES (:g, :e, :t) RETURNING id"),
                            {"g": uuid.uuid4().hex, "e": f"a{uuid.uuid4().hex[:6]}@y.edu", "t": when}).scalar_one()
            ids.append(sid)
        fast, slow = ids
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'notes', 'h', 't', '{}') RETURNING id"), {"s": fast}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'c', 'x', :t)"),
                  {"s": fast, "i": item, "t": when.replace(hour=10)})      # within 24h -> activated
        late = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                              "VALUES (:s, 'notes', 'h', 't', '{}') RETURNING id"), {"s": slow}).scalar_one()
        c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, created_at) "
                       "VALUES (:s, :i, 'notes', 1, 'c', 'x', :t)"),
                  {"s": slow, "i": late, "t": when.replace(day=17)})       # two days later -> not activated
    try:
        signups, activated = _activation(billing_engine, 2, asof)
        assert signups - base[0] == 2
        assert activated - base[1] == 1
    finally:
        with owner_engine.begin() as c:
            c.execute(text("DELETE FROM students WHERE id = ANY(:ids)"), {"ids": ids})


def test_the_admin_home_shows_the_activation_number(owner_engine, app_engine, billing_engine, migrated_db):
    admin_email = f"admin{uuid.uuid4().hex[:6]}@y.edu"
    cl = _admin_client(migrated_db, app_engine, billing_engine, admin_email, admin_email=admin_email)
    page = cl.get("/admin")
    assert page.status_code == 200 and "Activation:" in page.text and "within 24h" in page.text
