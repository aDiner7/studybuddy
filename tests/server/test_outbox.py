"""Account emails (Ari, 2026-10-08): the night-not-scheduled email goes once to a student whose
agent connected over a day ago and closed no run in their night (whoami's test), never after the
stop link, never without a key; a lost answer is asked again under one idempotency key, a refusal
is released, and one student's failure never stops the rest."""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from studybuddy_server import auth, campus, outbox
from studybuddy_server.app import Deps, create_app
from tests.server.test_billing import LINK, _settings

NY = ZoneInfo("America/New_York")
MADE: list = []


class Resend:
    def __init__(self, status=200, lose=False, before=None):
        self.status, self.lose, self.before, self.sent = status, lose, before, []

    def __call__(self, url, headers, timeout, json):
        if self.before:
            self.before(json)
        self.sent.append({**json, "key": headers["Idempotency-Key"]})
        if self.lose:
            raise httpx.ReadTimeout("taken, then the answer was lost")
        return type("R", (), {"status_code": self.status})()


@pytest.fixture(autouse=True)
def _key_and_cleanup(monkeypatch, owner_engine):
    monkeypatch.setenv("STUDYBUDDY_RESEND_KEY", "re_test")
    yield
    # These students' silent agents are the 07:00 check's problems too: gone after each test.
    with owner_engine.begin() as c:
        c.execute(text("DELETE FROM students WHERE id = ANY(:ids)"), {"ids": MADE})
    MADE.clear()


def _ny(hour: int) -> datetime:
    """The last time it was `hour`:30 in New York, in either half of the year."""
    now = datetime.now(NY)
    at = now.replace(hour=hour, minute=30, second=0, microsecond=0)
    return (at if at < now else at - timedelta(days=1)).astimezone(timezone.utc)


def _student(owner_engine, connected_ago=timedelta(days=2), run_at: int | None = 7, name="Avi Rouhani"):
    email = f"n{uuid.uuid4().hex[:8]}@mail.yu.edu"
    with owner_engine.begin() as c:
        sid = c.execute(text("INSERT INTO students (google_sub, email, name) VALUES (:g, :e, :n) RETURNING id"),
                        {"g": uuid.uuid4().hex, "e": email, "n": name}).scalar_one()
        c.execute(text("INSERT INTO milestones (student_id, name, at) VALUES (:s, 'agent_connected', now() - :a)"),
                  {"s": sid, "a": connected_ago})
        if run_at is not None:
            c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) VALUES (:s, :at, 'report_run', true)"),
                      {"s": sid, "at": _ny(run_at)})
    MADE.append(sid)
    return sid, email


def _to(resend):
    return [m["to"][0] for m in resend.sent]


def _age_claims(owner_engine, sid):
    with owner_engine.begin() as c:
        c.execute(text("UPDATE emails_sent SET claimed_at = now() - interval '1 hour' WHERE student_id = :s"), {"s": sid})


def test_an_unscheduled_night_is_mailed_once_with_the_ask(owner_engine):
    sid, email = _student(owner_engine)            # ran at 07:30, the morning, not the night
    resend = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    mine = [m for m in resend.sent if m["to"] == [email]]
    assert len(mine) == 1
    assert mine[0]["subject"] == "Finn isn't running overnight yet"
    assert "Hi Avi," in mine[0]["text"] and "Set up StudyBuddy to run overnight in one click" in mine[0]["text"]
    assert f"https://studybuddy.test/email/schedule?s={sid}" in mine[0]["text"], "a one-click link, not a paste"
    assert "paste this" not in mine[0]["text"]
    assert outbox.stop_link("https://studybuddy.test", "secret", sid) in mine[0]["text"]
    assert mine[0]["headers"]["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert mine[0]["key"] == f"studybuddy-night_unscheduled-{sid}"
    _age_claims(owner_engine, sid)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    assert _to(resend).count(email) == 1, "each kind goes to a student once"


def test_the_night_is_whoamis_night(owner_engine):
    """Codex, 2026-10-08: the email read 02:00-05:59 and whoami 03:00-06:59. A 06:30 run is the
    schedule working; a 02:30 one, before the agent's hour, is not."""
    _, late = _student(owner_engine, run_at=6)
    _, early = _student(owner_engine, run_at=2)
    resend = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    assert late not in _to(resend) and early in _to(resend)
    assert [h for h in range(24) if campus.in_night(h, 2)] == [3, 4, 5, 6]


def test_no_mail_for_a_new_connection_or_without_a_key(owner_engine, monkeypatch):
    _, new = _student(owner_engine, connected_ago=timedelta(hours=3))
    resend = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    assert new not in _to(resend)
    _student(owner_engine)
    monkeypatch.delenv("STUDYBUDDY_RESEND_KEY")
    quiet = Resend()
    assert outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=quiet) == 0 and not quiet.sent


def test_a_lost_answer_is_asked_again_under_the_same_key(owner_engine):
    """Codex P1: Resend took the mail and the answer was lost. The claim stays, and the next sweep asks
    again with the same Idempotency-Key, which Resend sends once."""
    sid, email = _student(owner_engine)
    lost = Resend(lose=True)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=lost)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=lost)
    assert _to(lost).count(email) == 1, "a claim under fifty minutes old is in flight, not asked again"
    _age_claims(owner_engine, sid)
    again = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=again)
    assert [m["key"] for m in lost.sent + again.sent if m["to"] == [email]] == [f"studybuddy-night_unscheduled-{sid}"] * 2
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT sent_at IS NOT NULL FROM emails_sent WHERE student_id = :s"), {"s": sid}).scalar()


def test_a_refusal_is_released_and_tried_again(owner_engine):
    _, email = _student(owner_engine)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=Resend(status=403))
    again = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=again)
    assert email in _to(again)


def test_one_students_failure_never_stops_the_rest_or_claims_them(owner_engine, monkeypatch):
    """Codex P2: an email that cannot be written claimed nothing and aborted the cohort."""
    bad, bad_email = _student(owner_engine, name="Broken")
    _, good = _student(owner_engine)
    real = outbox.night_email

    def night_email(r, base_url, stop, schedule):
        if r.id == bad:
            raise RuntimeError("cannot write it")
        return real(r, base_url, stop, schedule)
    monkeypatch.setattr(outbox, "night_email", night_email)
    resend = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    assert good in _to(resend) and bad_email not in _to(resend)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM emails_sent WHERE student_id = :s"), {"s": bad}).scalar() == 0


def test_a_stop_or_new_address_during_a_sweep_is_obeyed(owner_engine):
    """Codex P2: the list was read once, so a student who stopped mid-sweep was mailed anyway."""
    first, first_email = _student(owner_engine)
    second, second_email = _student(owner_engine)
    third, third_email = _student(owner_engine)

    def meanwhile(json):
        with owner_engine.begin() as c:
            c.execute(text("UPDATE students SET emails_off = true WHERE id = :s"), {"s": second})
            c.execute(text("UPDATE students SET email = 'moved-' || email WHERE id = :s"), {"s": third})
    resend = Resend(before=meanwhile)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    to = _to(resend)
    assert first_email in to and second_email not in to and "moved-" + third_email in to


def test_a_sweep_stops_at_its_time_budget(owner_engine):
    _student(owner_engine)
    _student(owner_engine)
    ticks = iter([0, 0, outbox.BUDGET + 1, outbox.BUDGET + 2, outbox.BUDGET + 3] + [999] * 100)
    resend = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend, clock=lambda: next(ticks))
    assert len(resend.sent) == 1


def test_the_stop_link_stops_the_mail_and_a_forged_one_does_not(owner_engine, app_engine, billing_engine, migrated_db):
    sid, email = _student(owner_engine)
    cl = TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine,
                                    **LINK, verify=lambda c, u: auth.GoogleIdentity("x", "x@y.edu", "x"))),
                    follow_redirects=False)
    good = outbox.stop_token("csrf-secret", sid)
    page = cl.get(f"/email/stop?s={sid}&t={good}")
    assert page.status_code == 200 and "Stop emails" in page.text
    assert cl.post("/email/stop", data={"s": str(sid), "t": "0" * 32}).status_code == 400
    assert cl.post("/email/stop", data={"s": "not-a-uuid", "t": good}).status_code == 400
    assert cl.post("/email/stop", data={"s": str(sid), "t": good}).status_code == 200
    resend = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=resend)
    assert email not in _to(resend)


def test_a_retry_refused_keeps_the_claim_of_an_uncertain_send(owner_engine):
    """Codex pass 2: Resend took the mail, the answer was lost, and a retry was refused (a revoked key).
    Deleting the claim then let a fresh claim send again a day later, past Resend's 24-hour key."""
    sid, email = _student(owner_engine)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=Resend(lose=True))
    with owner_engine.connect() as c:
        first = c.execute(text("SELECT claimed_at FROM emails_sent WHERE student_id = :s"), {"s": sid}).scalar()
    _age_claims(owner_engine, sid)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=Resend(status=401))
    with owner_engine.connect() as c:
        kept = c.execute(text("SELECT claimed_at, sent_at FROM emails_sent WHERE student_id = :s"), {"s": sid}).one()
    assert kept.sent_at is None and kept.claimed_at <= first, "the claim stays, from the first attempt"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE emails_sent SET claimed_at = now() - interval '25 hours' WHERE student_id = :s"), {"s": sid})
    later = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=later)
    assert email not in _to(later), "given up, never sent a second time"


def test_the_daily_cap_holds_new_mail_but_never_a_retry(owner_engine, monkeypatch):
    """Codex pass 2: at the cap, a pending claim was never retried and its email was lost. The cap is
    set to the claims already made today, whoever else the test database holds, so no room is left."""
    sid, email = _student(owner_engine)
    _, waiting = _student(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO emails_sent (student_id, kind, claimed_at, to_addr, subject, body) "
                       "VALUES (:s, 'night_unscheduled', now() - interval '1 hour', :e, 's', 'b')"), {"s": sid, "e": email})
        today = c.execute(text("SELECT count(*) FROM emails_sent WHERE claimed_at > now() - interval '1 day'")).scalar()
    monkeypatch.setattr(outbox, "DAILY_CAP", today)
    again = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=again)
    assert email in _to(again), "the pending claim is retried at the cap"
    assert waiting not in _to(again), "a new email waits for room"


def test_a_sweep_waits_out_one_already_running(owner_engine):
    """Codex pass 3: two sweeps overlapping (one paused past the hour) could delete each other's claims and
    pass the cap together. A second sweep while one runs sends nothing; after it, the next one does."""
    _, email = _student(owner_engine)
    with owner_engine.connect() as other:
        assert other.execute(text("SELECT pg_try_advisory_lock(:k)"), {"k": outbox.LOCK}).scalar()
        blocked = Resend()
        assert outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=blocked) == 0 and not blocked.sent
        other.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": outbox.LOCK})
    after = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=after)
    assert email in _to(after)


def test_a_stale_attempt_never_undoes_a_newer_one(owner_engine):
    """Codex pass 4: A claims and is refused, but pauses before writing that down; its lock is lost and B
    retries, sends and stamps the claim; A wakes and deleted B's claim, so a second email went a day later.
    Each attempt now holds its own token, and A's delete names a token no row holds any more."""
    sid, email = _student(owner_engine)
    newer = Resend()

    def b_runs_while_a_is_paused(json):
        _age_claims(owner_engine, sid)
        outbox._sweep(owner_engine, "https://studybuddy.test", "secret", newer, lambda: 0)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=Resend(status=403, before=b_runs_while_a_is_paused))
    assert email in _to(newer)
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT sent_at IS NOT NULL FROM emails_sent WHERE student_id = :s"), {"s": sid}).scalar()


def test_a_send_past_its_deadline_is_unknown_and_frees_the_sweep(monkeypatch):
    """Codex pass 4: httpx's timeout is per read, so a trickling answer held the sweep's lock."""
    import threading
    monkeypatch.setattr(outbox, "DEADLINE", 0.2)
    release = threading.Event()

    def slow(url, headers, timeout, json):
        release.wait(5)
        return type("R", (), {"status_code": 200})()
    try:
        assert outbox.send("a@b.edu", "s", "b", "https://stop", key="k", post=slow) == outbox.UNKNOWN
    finally:
        release.set()


def test_a_send_that_cannot_start_now_is_never_made_later(monkeypatch):
    """Codex pass 5: past the deadline, sends queued behind hung ones went out hours later, after a stop
    or past the key's day. A send starts at once or is not made, and reads as unknown."""
    import threading
    monkeypatch.setattr(outbox, "DEADLINE", 0.2)
    monkeypatch.setattr(outbox, "_INFLIGHT", threading.BoundedSemaphore(1))
    release, calls = threading.Event(), []

    def hung(url, headers, timeout, json):
        calls.append(json["to"][0])
        release.wait(5)
        return type("R", (), {"status_code": 200})()
    try:
        assert outbox.send("first@b.edu", "s", "b", "https://stop", key="k1", post=hung) == outbox.UNKNOWN
        assert outbox.send("second@b.edu", "s", "b", "https://stop", key="k2", post=hung) == outbox.UNKNOWN
    finally:
        release.set()
    import time
    time.sleep(0.3)
    assert calls == ["first@b.edu"], "the second was never made, then or later"


def test_a_retry_sends_the_first_email_word_for_word(owner_engine):
    """Codex pass 5: a retry rebuilt the email, and a changed count or name under the same key was
    refused by Resend until the claim lapsed. A different payload under a used key means one went."""
    sid, email = _student(owner_engine)
    lost = Resend(lose=True)
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=lost)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET name = 'Renamed Person' WHERE id = :s"), {"s": sid})
    _age_claims(owner_engine, sid)
    again = Resend()
    outbox.sweep(owner_engine, "https://studybuddy.test", "secret", post=again)
    first = [m for m in lost.sent if m["to"] == [email]][0]
    retry = [m for m in again.sent if m["to"] == [email]][0]
    assert (retry["subject"], retry["text"]) == (first["subject"], first["text"])
    conflict = type("R", (), {"status_code": 409, "json": lambda self: {"name": "invalid_idempotent_request"}})()
    assert outbox.send("a@b.edu", "s", "b", "https://stop", key="k", post=lambda *a, **k: conflict) == outbox.SENT
    busy = type("R", (), {"status_code": 409, "json": lambda self: {"name": "concurrent_idempotent_requests"}})()
    assert outbox.send("a@b.edu", "s", "b", "https://stop", key="k", post=lambda *a, **k: busy) == outbox.UNKNOWN


def test_a_mail_apps_one_click_stop_works(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex pass 5: RFC 8058's POST carries the link's query and only List-Unsubscribe=One-Click."""
    from urllib.parse import urlsplit
    sid, _ = _student(owner_engine)
    cl = TestClient(create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine, billing=billing_engine,
                                    **LINK, verify=lambda c, u: auth.GoogleIdentity("x", "x@y.edu", "x"))),
                    follow_redirects=False)
    link = urlsplit(outbox.stop_link("http://testserver", "csrf-secret", sid))
    forged = link.query.replace("t=", "t=0")
    assert cl.post(f"/email/stop?{forged}", data={"List-Unsubscribe": "One-Click"}).status_code == 400
    assert cl.post(f"{link.path}?{link.query}", data={"List-Unsubscribe": "One-Click"}).status_code == 200
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT emails_off FROM students WHERE id = :s"), {"s": sid}).scalar()


def test_an_unticked_classs_stray_is_not_counted_ready(owner_engine):
    """Codex pass 4 (2026-10-09): the night email's waiting count leaves out an item Finn will never start."""
    sid, _ = _student(owner_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'ART-2000', 'x') RETURNING id"),
                           {"u": uni, "c": 600000 + uuid.uuid4().int % 99999}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id, finn_on) VALUES (:s, :c, false)"),
                  {"s": sid, "c": course})
        for kind in ("notes", "syllabus"):
            c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
                           "VALUES (:s, :k, :c, :h, 't', '{}')"), {"s": sid, "k": kind, "c": course, "h": uuid.uuid4().hex})
        assert [r.waiting for r in outbox.due(c, sid)] == [1], "the syllabus reading, not the stray"
