"""The weekly check-in (G5, the hours-saved metric): once a week an eligible student is mailed two
questions through the account-email path, near the week's end; the one-click link records the answer
without a session and fires a PostHog event; the admin sees the weekly average and the response rate."""
from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, checkin, outbox, posthog
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from tests.server.test_billing import LINK, _settings

NY = ZoneInfo("America/New_York")
MADE: list = []


class Resend:
    def __init__(self, status=200):
        self.status, self.sent = status, []

    def __call__(self, url, headers, timeout, json):
        self.sent.append({**json, "key": headers["Idempotency-Key"]})
        return type("R", (), {"status_code": self.status})()


@pytest.fixture(autouse=True)
def _key_and_cleanup(monkeypatch, owner_engine):
    monkeypatch.setenv("STUDYBUDDY_RESEND_KEY", "re_test")
    yield
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = ANY(:ids)"), {"ids": MADE})
    MADE.clear()


def _student(owner_engine, connected_ago=timedelta(days=2), emails_off=False, state="active"):
    email = f"n{uuid.uuid4().hex[:8]}@mail.yu.edu"
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email, name, state, emails_off) "
                             "VALUES (:g, :e, 'Avi Rouhani', :st, :off) RETURNING id"),
                        {"g": uuid.uuid4().hex, "e": email, "st": state, "off": emails_off}).scalar_one()
        if connected_ago is not None:
            c.execute(text("INSERT INTO milestones (student_id, name, at) VALUES (:s, 'agent_connected', now() - :a)"),
                      {"s": sid, "a": connected_ago})
    MADE.append(sid)
    return sid, email


def _friday(hour=10) -> datetime:
    """A recent Friday at `hour`:00 in New York."""
    now = datetime.now(NY)
    at = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    while at.weekday() != 4 or at > now:
        at -= timedelta(days=1)
    return at


def _rows(owner_engine, sid):
    with owner_engine.connect() as c:
        return c.execute(text("SELECT week, hours_saved, grades, answered_at FROM check_ins WHERE student_id = :s"),
                         {"s": sid}).all()


# ---- the sweep ------------------------------------------------------------

def test_the_weekly_checkin_is_mailed_once_with_one_click_links(owner_engine):
    sid, email = _student(owner_engine)
    resend = Resend()
    friday = _friday()
    n = checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=friday, post=resend)
    assert n == 1
    assert [m["to"][0] for m in resend.sent] == [email]
    body = resend.sent[0]["text"]
    week = checkin.week_of(friday)
    assert friday.weekday() == 4 and week.weekday() == 0
    # Both questions, and one-click links carrying a signed token and the pressed answer.
    assert "how many hours did StudyBuddy save you" in body and "grades steady, up, or down" in body
    assert f"/checkin?s={sid}&w={week.isoformat()}" in body and "&g=up" in body and "&h=" in body
    # The row is written when the mail goes: it is the response rate's denominator, not yet answered.
    rows = _rows(owner_engine, sid)
    assert len(rows) == 1 and rows[0].week == week and rows[0].answered_at is None


def test_nothing_is_sent_before_friday(owner_engine):
    sid, _ = _student(owner_engine)
    monday = _friday() - timedelta(days=4)
    assert monday.weekday() == 0
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=monday, post=Resend()) == 0
    assert _rows(owner_engine, sid) == []


def test_a_student_is_asked_once_a_week(owner_engine):
    _student(owner_engine)
    friday, resend = _friday(), Resend()
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=friday, post=resend) == 1
    # A second sweep the same week sends nothing more: the row from the first is the once-a-week guard.
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=friday, post=Resend()) == 0


def test_no_checkin_without_a_key_or_for_a_stopped_or_new_account(owner_engine, monkeypatch):
    _student(owner_engine)
    monkeypatch.delenv("STUDYBUDDY_RESEND_KEY", raising=False)
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=_friday(), post=Resend()) == 0
    monkeypatch.setenv("STUDYBUDDY_RESEND_KEY", "re_test")
    # A stopped account and one connected under a day ago are both passed over.
    _student(owner_engine, emails_off=True)
    _student(owner_engine, connected_ago=timedelta(hours=2))
    n = checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=_friday(), post=Resend())
    assert n == 1   # only the first, eligible student


def test_an_unknown_send_is_claimed_but_never_asked_twice(owner_engine):
    sid, _ = _student(owner_engine)
    friday = _friday()
    # Resend answers 500: the outcome is unknown — the mail may have gone, so the row is claimed and the
    # student is not asked again, no second mail past the idempotency key's day.
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=friday, post=Resend(500)) == 0
    rows = _rows(owner_engine, sid)
    assert len(rows) == 1 and rows[0].answered_at is None
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=friday, post=Resend()) == 0


def test_a_refused_send_leaves_no_row_to_skew_the_rate(owner_engine):
    sid, _ = _student(owner_engine)
    # Resend answers 422: a 4xx that will not change proves nothing went, so no claim lingers in the
    # denominator and next week asks again.
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=_friday(), post=Resend(422)) == 0
    assert _rows(owner_engine, sid) == []


def test_the_day_is_shared_with_the_account_emails(owner_engine, monkeypatch):
    sid, _ = _student(owner_engine)
    # The account emails (outbox) fill the day's Resend budget; the check-in then finds no room.
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO emails_sent (student_id, kind, to_addr, subject, body) "
                       "VALUES (:s, 'night_unscheduled', 'a@b.edu', 's', 'b')"), {"s": sid})
        spent = c.execute(text("SELECT count(*) FROM emails_sent WHERE claimed_at > now() - interval '1 day'")
                          ).scalar_one()
    monkeypatch.setattr(checkin, "DAILY_CAP", spent)
    assert checkin.sweep(owner_engine, "http://testserver", "csrf-secret", now=_friday(), post=Resend()) == 0
    assert _rows(owner_engine, sid) == []


# ---- the one-click answer -------------------------------------------------

def _app(migrated_db, app_engine, billing_engine):
    refuse = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test reached out"))   # noqa: E731
    return TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine,
                                      **LINK, verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, "x@x", "x"),
                                      canvas_delete=refuse, google_revoke=refuse)), follow_redirects=False)


def test_the_one_click_link_records_the_answer_and_fires_posthog(owner_engine, app_engine, billing_engine,
                                                                 migrated_db, monkeypatch):
    sid, _ = _student(owner_engine)
    week = checkin.week_of(_friday())
    t = checkin.token("csrf-secret", sid, week)
    cl = _app(migrated_db, app_engine, billing_engine)
    events: list = []
    monkeypatch.setattr(posthog, "capture", lambda *a, **k: events.append((a, k)))

    # The link lands on a form with the pressed grade already chosen; the GET writes nothing.
    page = cl.get(f"/checkin?s={sid}&w={week.isoformat()}&t={t}&g=up")
    assert page.status_code == 200 and "value='up' checked" in page.text.replace('"', "'")
    assert _rows(owner_engine, sid) == []

    r = cl.post("/checkin", data={"s": str(sid), "w": week.isoformat(), "t": t, "hours": "3.5", "grades": "up"})
    assert r.status_code == 200 and "Thanks" in r.text
    rows = _rows(owner_engine, sid)
    assert len(rows) == 1 and float(rows[0].hours_saved) == 3.5 and rows[0].grades == "up" and rows[0].answered_at
    assert len(events) == 1
    args, _kw = events[0]
    assert args[2] == "checkin_answered" and args[3]["hours_saved"] == 3.5 and args[3]["grades"] == "up"


def test_two_clicks_merge_hours_and_grades(owner_engine, app_engine, billing_engine, migrated_db, monkeypatch):
    sid, _ = _student(owner_engine)
    week = checkin.week_of(_friday())
    t = checkin.token("csrf-secret", sid, week)
    cl = _app(migrated_db, app_engine, billing_engine)
    monkeypatch.setattr(posthog, "capture", lambda *a, **k: None)
    assert cl.post("/checkin", data={"s": str(sid), "w": week.isoformat(), "t": t, "hours": "2"}).status_code == 200
    assert cl.post("/checkin", data={"s": str(sid), "w": week.isoformat(), "t": t, "grades": "down"}).status_code == 200
    rows = _rows(owner_engine, sid)
    assert len(rows) == 1 and float(rows[0].hours_saved) == 2 and rows[0].grades == "down"


def test_a_forged_or_empty_link_is_refused(owner_engine, app_engine, billing_engine, migrated_db, monkeypatch):
    sid, _ = _student(owner_engine)
    week = checkin.week_of(_friday())
    good = checkin.token("csrf-secret", sid, week)
    cl = _app(migrated_db, app_engine, billing_engine)
    monkeypatch.setattr(posthog, "capture", lambda *a, **k: None)
    assert cl.get(f"/checkin?s={sid}&w={week.isoformat()}&t=deadbeef").status_code == 400
    assert cl.post("/checkin", data={"s": str(sid), "w": week.isoformat(), "t": "nope", "grades": "up"}).status_code == 400
    # A valid token but no answer at all is a bad request, not a blank row.
    assert cl.post("/checkin", data={"s": str(sid), "w": week.isoformat(), "t": good}).status_code == 400
    assert _rows(owner_engine, sid) == []


# ---- the units ------------------------------------------------------------

def test_parse_hours_keeps_only_a_number_in_range():
    assert checkin.parse_hours("3") == 3.0
    assert checkin.parse_hours("3.56") == 3.6
    assert checkin.parse_hours("") is None and checkin.parse_hours("lots") is None
    assert checkin.parse_hours("-1") is None and checkin.parse_hours("200") is None


def test_the_token_is_per_student_and_week():
    a, b = uuid.uuid4(), uuid.uuid4()
    w = date(2026, 10, 19)
    assert checkin.token("sec", a, w) == checkin.token("sec", a, w)
    assert checkin.token("sec", a, w) != checkin.token("sec", b, w)
    assert checkin.token("sec", a, w) != checkin.token("sec", a, date(2026, 10, 26))


# ---- the admin view -------------------------------------------------------

def _seed_checkin(owner_engine, week, hours, grades, answered=True):
    sid, _ = _student(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO check_ins (student_id, week, hours_saved, grades, answered_at) "
                       "VALUES (:s, :w, :h, :g, CASE WHEN :ans THEN now() ELSE NULL END)"),
                  {"s": sid, "w": week, "h": hours, "g": grades, "ans": answered})
    return sid


def test_admin_checkin_shows_the_average_and_response_rate(owner_engine, app_engine, billing_engine, migrated_db,
                                                           monkeypatch):
    week = date(2026, 10, 19)
    _seed_checkin(owner_engine, week, 4, "up")
    _seed_checkin(owner_engine, week, 6, "steady")
    _seed_checkin(owner_engine, week, None, "", answered=False)   # sent, never answered
    admin_email = f"admin{uuid.uuid4().hex[:8]}@x.com"
    settings = replace(_settings(migrated_db["app"]), admin_emails=(admin_email,))
    refuse = lambda *a, **k: (_ for _ in ()).throw(AssertionError("a test reached out"))   # noqa: E731
    deps = Deps(settings=settings, engine=app_engine, billing=billing_engine, **LINK,
                verify=lambda c, u: auth.GoogleIdentity(uuid.uuid4().hex, admin_email, "x"),
                canvas_delete=refuse, google_revoke=refuse)
    cl = TestClient(create_app(deps), follow_redirects=False)
    cl.get("/auth/google")
    cl.get(f"/auth/google/callback?code=ok&state={cl.cookies.get('studybuddy_oauth_state')}")

    r = cl.get("/admin/checkin")
    assert r.status_code == 200
    # Two of three answered → 67%; average of 4 and 6 → 5.0 h.
    assert "67%" in r.text and "5.0 h" in r.text
    assert "2 / 3" in r.text and "1 up" in r.text and "1 steady" in r.text
    # The admin gate holds: a stranger gets 403.
    deps2 = replace(deps, settings=replace(settings, admin_emails=()))
    cl2 = TestClient(create_app(deps2), follow_redirects=False)
    cl2.get("/auth/google")
    cl2.get(f"/auth/google/callback?code=ok&state={cl2.cookies.get('studybuddy_oauth_state')}")
    assert cl2.get("/admin/checkin").status_code == 403
