"""The missing-work email (decision 2026-11-28): StudyBuddy mails a student, at most once a day, the work Canvas newly
marks missing. What is missing when StudyBuddy first watches a student is recorded and never mailed."""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import missing_work, outbox

MADE: list = []
UNIS: list = []


class Resend:
    def __init__(self, status=200):
        self.status, self.sent = status, []

    def __call__(self, url, headers, timeout, json):
        self.sent.append({**json, "key": headers["Idempotency-Key"]})
        return type("R", (), {"status_code": self.status})()


@pytest.fixture(autouse=True)
def _key_and_cleanup(monkeypatch, owner_engine):
    """The sweep mails every eligible student in the shared database: other files' students are stopped for the
    test and given back after, so a count here is this file's students only."""
    monkeypatch.setenv("STUDYBUDDY_RESEND_KEY", "re_test")
    with owner_engine.begin() as c:
        others = c.execute(text("UPDATE students SET emails_off = true WHERE NOT emails_off RETURNING id")).scalars().all()
    yield
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET emails_off = false WHERE id = ANY(:ids)"), {"ids": others})
        c.execute(text("DELETE FROM students WHERE id = ANY(:ids)"), {"ids": MADE})
        c.execute(text("DELETE FROM courses WHERE university_id = ANY(:u)"), {"u": UNIS})
        c.execute(text("DELETE FROM universities WHERE id = ANY(:u)"), {"u": UNIS})
    MADE.clear()
    UNIS.clear()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _student(owner_engine, emails_off=False):
    tag = uuid.uuid4().hex[:8]
    with owner_engine.begin() as c:
        uni = c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) "
                             "VALUES (:s, 'Test U', :o, 'America/New_York') RETURNING id"),
                        {"s": f"t{tag}", "o": f"https://{tag}.instructure.com"}).scalar_one()
        sid = c.execute(text("INSERT INTO students (google_sub, email, name, state, emails_off, university_id) "
                             "VALUES (:g, :e, 'Sam Levi', 'active', :off, :u) RETURNING id"),
                        {"g": uuid.uuid4().hex, "e": f"m{tag}@mail.yu.edu", "off": emails_off,
                         "u": uni}).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, 123, 'ECO 1101', 'Economics') RETURNING id"), {"u": uni}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    UNIS.append(uni)
    MADE.append(sid)
    return sid


def _assignment(owner_engine, sid, aid, name="Problem Set 6", due_ago=timedelta(days=2), missing=True,
                excused=False, state="unsubmitted", read_ago=timedelta(0)):
    a = {"id": aid, "name": name, "due_at": (_now() - due_ago).isoformat(),
         "html_url": f"https://yu.instructure.com/courses/123/assignments/{aid}",
         "submission": {"missing": missing, "excused": excused, "workflow_state": state}}
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload, "
                       "fetched_at) VALUES (:s, 'assignments', :i, 123, :p, now() - :r) "
                       "ON CONFLICT (student_id, endpoint, canvas_id) DO UPDATE SET payload = EXCLUDED.payload, "
                       "fetched_at = EXCLUDED.fetched_at"),
                  {"s": sid, "i": aid, "p": json.dumps(a), "r": read_ago})


def _sweep(owner_engine, resend, now=None):
    return missing_work.sweep(owner_engine, "http://testserver", "csrf-secret", now=now or _now(), post=resend)


def _watched(owner_engine, sid):
    """The first scan, as if it ran over a week ago: everything due since is news."""
    _sweep(owner_engine, Resend())
    with owner_engine.begin() as c:
        c.execute(text("UPDATE missing_watch SET since = now() - interval '8 days' WHERE student_id = :s"), {"s": sid})


def _age_claims(owner_engine, sid, hours, yesterday=None):
    """Move the student's email claims `hours` into the past, the day in each key with them (the database's clock
    decides the 23-hour retry and the one-a-day gate, so the Python `now` cannot stand in for it). A claim keeps the
    day it was made on, so its key stays; a whole day back moves its day too, freeing today's for a new claim."""
    with owner_engine.begin() as c:
        c.execute(text("UPDATE missing_digests SET claimed_at = claimed_at - make_interval(hours => :h), "
                       "sent_at = sent_at - make_interval(hours => :h), tried_at = tried_at - make_interval(hours => :h), "
                       "day = day - :back WHERE student_id = :s"),
                  {"s": sid, "h": hours, "back": int(hours >= 24 if yesterday is None else yesterday)})


def _ids(owner_engine, sid, now=None):
    with owner_engine.connect() as c:
        return [r.assignment_id for r in missing_work.missing_now(c, sid, now or _now())]


# ---- the rule ---------------------------------------------------------------

def test_missing_due_two_days_ago_read_now_is_missing(owner_engine):
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1)
    assert _ids(owner_engine, sid) == [1]


@pytest.mark.parametrize("kw", [
    {"missing": False},
    {"excused": True},
    {"state": "submitted"},
    {"state": "graded"},
    {"due_ago": timedelta(days=8)},
    {"due_ago": timedelta(days=-1)},
    {"read_ago": timedelta(hours=40)},
], ids=["not-flagged", "excused", "submitted", "graded", "due-8d-ago", "not-due-yet", "read-40h-ago"])
def test_what_is_not_missing_now(owner_engine, kw):
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1, **kw)
    assert _ids(owner_engine, sid) == []


def test_a_hidden_class_is_not_missing(owner_engine):
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE enrolments SET dropped = true WHERE student_id = :s"), {"s": sid})
    assert _ids(owner_engine, sid) == []


def test_an_extension_student_is_judged_by_the_extensions_last_listing(owner_engine):
    """Ingest bumps every assignment row's fetched_at; the extension's listing says when Canvas was read."""
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload, fetched_at) "
                       "VALUES (:s, 'extension_sync', 0, '{}', now() - interval '40 hours')"), {"s": sid})
    assert _ids(owner_engine, sid) == []
    with owner_engine.begin() as c:
        c.execute(text("UPDATE canvas_snapshots SET fetched_at = now() WHERE student_id = :s "
                       "AND endpoint = 'extension_sync'"), {"s": sid})
    assert _ids(owner_engine, sid) == [1]


# ---- the sweep --------------------------------------------------------------

def test_the_first_scan_records_the_backlog_and_mails_nothing(owner_engine):
    sid = _student(owner_engine)
    for i in (1, 2, 3):
        _assignment(owner_engine, sid, i, name=f"PS {i}")
    resend = Resend()
    assert _sweep(owner_engine, resend) == 0
    assert resend.sent == []
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM missing_alerts WHERE student_id = :s AND baseline"),
                         {"s": sid}).scalar() == 3
    assert _sweep(owner_engine, resend) == 0, "the backlog is never mailed later either"


def test_a_clean_first_scan_then_one_missing_item_is_one_email(owner_engine):
    sid = _student(owner_engine)
    resend = Resend()
    assert _sweep(owner_engine, resend) == 0
    with owner_engine.begin() as c:
        c.execute(text("UPDATE missing_watch SET since = now() - interval '3 days' WHERE student_id = :s"), {"s": sid})
    _assignment(owner_engine, sid, 7)
    assert _sweep(owner_engine, resend) == 1
    m = resend.sent[0]
    assert m["subject"] == "Missing in Canvas: Problem Set 6 (ECO 1101)"
    assert "https://yu.instructure.com/courses/123/assignments/7" in m["text"]
    assert "http://testserver/email/stop" in m["text"]
    assert m["key"].startswith(f"studybuddy-missing-{sid}-")


def test_two_new_items_are_one_email_and_each_is_named_once(owner_engine):
    sid = _student(owner_engine)
    resend = Resend()
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    _assignment(owner_engine, sid, 2, name="PS 2")
    assert _sweep(owner_engine, resend) == 1
    assert resend.sent[0]["subject"] == "Missing in Canvas: 2 assignments"
    assert "PS 1" in resend.sent[0]["text"] and "PS 2" in resend.sent[0]["text"]
    _age_claims(owner_engine, sid, 25)
    assert _sweep(owner_engine, resend) == 0, "an item is named in an email once, ever"


def test_one_email_a_day(owner_engine):
    sid = _student(owner_engine)
    resend = Resend()
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    assert _sweep(owner_engine, resend) == 1
    _assignment(owner_engine, sid, 2, name="PS 2")
    assert _sweep(owner_engine, resend) == 0
    _age_claims(owner_engine, sid, 25)
    assert _sweep(owner_engine, resend) == 1
    assert "PS 2" in resend.sent[1]["text"] and "PS 1" not in resend.sent[1]["text"]


def test_an_unknown_outcome_is_resent_word_for_word_under_the_same_key(owner_engine):
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    lost = Resend(status=503)
    assert _sweep(owner_engine, lost) == 0
    _assignment(owner_engine, sid, 2, name="PS 2")       # new since: not in the retried email
    ok = Resend()
    assert _sweep(owner_engine, ok) == 1
    assert (ok.sent[0]["key"], ok.sent[0]["text"]) == (lost.sent[0]["key"], lost.sent[0]["text"])


def test_a_refused_first_attempt_frees_the_items_for_the_next_hour(owner_engine):
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    assert _sweep(owner_engine, Resend(status=422)) == 0
    ok = Resend()
    assert _sweep(owner_engine, ok) == 1
    assert "Problem Set 6" in ok.sent[0]["text"]


def test_a_stopped_student_is_never_mailed(owner_engine):
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET emails_off = true WHERE id = :s"), {"s": sid})
    resend = Resend()
    assert _sweep(owner_engine, resend) == 0 and resend.sent == []


def test_no_room_left_today_claims_nothing(owner_engine, monkeypatch):
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    monkeypatch.setattr(missing_work, "DAILY_CAP", -10_000)
    resend = Resend()
    assert _sweep(owner_engine, resend) == 0 and resend.sent == []
    monkeypatch.undo()
    monkeypatch.setenv("STUDYBUDDY_RESEND_KEY", "re_test")
    assert _sweep(owner_engine, Resend()) == 1, "the item waits for room, it is not lost"


def test_without_a_resend_key_nothing_is_read_or_sent(owner_engine, monkeypatch):
    sid = _student(owner_engine)
    monkeypatch.delenv("STUDYBUDDY_RESEND_KEY")
    assert _sweep(owner_engine, Resend()) == 0
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM missing_watch WHERE student_id = :s"), {"s": sid}).scalar() == 0


def test_the_days_resend_budget_counts_all_three_senders(owner_engine):
    sid = _student(owner_engine)
    with owner_engine.connect() as c:
        before = outbox.spent_today(c)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO missing_digests (student_id, day, to_addr, subject, body) "
                       "VALUES (:s, current_date, 'x@y.z', 's', 'b')"), {"s": sid})
    with owner_engine.connect() as c:
        assert outbox.spent_today(c) == before + 1


def test_work_due_before_studybuddy_began_watching_is_never_mailed(owner_engine):
    """A watch row written while Canvas was unread (stale or no data) must not let the backlog through later."""
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1, name="Old", due_ago=timedelta(days=2), read_ago=timedelta(hours=40))
    resend = Resend()
    assert _sweep(owner_engine, resend) == 0                  # first scan: stale, records the watch, finds nothing
    with owner_engine.begin() as c:
        c.execute(text("UPDATE missing_watch SET since = now() - interval '1 day' WHERE student_id = :s"), {"s": sid})
    _assignment(owner_engine, sid, 1, name="Old", due_ago=timedelta(days=2))          # now read fresh
    _assignment(owner_engine, sid, 2, name="New", due_ago=timedelta(hours=12))
    assert _sweep(owner_engine, resend) == 1
    assert "New" in resend.sent[0]["text"] and "Old" not in resend.sent[0]["text"]


def test_a_claim_with_no_answer_is_retried_after_midnight_under_its_own_days_key(owner_engine):
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    lost = Resend(status=503)
    assert _sweep(owner_engine, lost) == 0
    _age_claims(owner_engine, sid, 20)                 # claimed at 21:00 yesterday; now the next morning
    ok = Resend()
    assert _sweep(owner_engine, ok) == 1
    assert (ok.sent[0]["key"], ok.sent[0]["text"]) == (lost.sent[0]["key"], lost.sent[0]["text"])


def test_a_retry_sent_after_midnight_still_counts_as_the_days_one_email(owner_engine):
    """Codex pass 2: the retry and the once-a-day gate run on one clock, a rolling day from the claim."""
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    assert _sweep(owner_engine, Resend(status=503)) == 0
    _age_claims(owner_engine, sid, 10, yesterday=True)  # claimed 21:30 yesterday, under yesterday's key
    assert _sweep(owner_engine, Resend()) == 1         # the retry goes at 07:30
    _assignment(owner_engine, sid, 2, name="PS 2")
    second = Resend()
    assert _sweep(owner_engine, second) == 0 and second.sent == [], "no second email an hour later"
    _age_claims(owner_engine, sid, 24, yesterday=False)  # a day after that email went
    later = Resend()
    assert _sweep(owner_engine, later) == 1 and "PS 2" in later.sent[0]["text"]


def test_a_claim_never_answered_in_23_hours_is_given_up_and_frees_the_student(owner_engine, caplog):
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    assert _sweep(owner_engine, Resend(status=503)) == 0
    _age_claims(owner_engine, sid, 25)
    _assignment(owner_engine, sid, 2, name="PS 2")
    ok = Resend()
    with caplog.at_level("WARNING", logger="studybuddy_server.missing_work"):
        assert _sweep(owner_engine, ok) == 1
    assert "PS 2" in ok.sent[0]["text"] and "PS 1" not in ok.sent[0]["text"], "given up, never resent"
    assert "given up" in caplog.text


def test_a_retry_sent_late_starts_the_day_from_its_send(owner_engine):
    """Codex pass 3: the rolling day runs from when the one email went, not from when it was first claimed."""
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    assert _sweep(owner_engine, Resend(status=503)) == 0
    _age_claims(owner_engine, sid, 22, yesterday=True)
    assert _sweep(owner_engine, Resend()) == 1          # the retry finally goes, 22 h after the claim
    _age_claims(owner_engine, sid, 2, yesterday=False)  # two hours later: the claim is 24 h old, the send 2 h
    _assignment(owner_engine, sid, 2, name="PS 2")
    second = Resend()
    assert _sweep(owner_engine, second) == 0 and second.sent == []


def test_a_given_up_claim_still_holds_the_students_day(owner_engine):
    """Codex pass 3: a claim given up at 23 h is kept, so nothing new goes until a day after it."""
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    assert _sweep(owner_engine, Resend(status=503)) == 0
    _age_claims(owner_engine, sid, 23, yesterday=True)
    _assignment(owner_engine, sid, 2, name="PS 2")
    held = Resend()
    assert _sweep(owner_engine, held) == 0 and held.sent == []
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT given_up_at IS NOT NULL FROM missing_digests WHERE student_id = :s"),
                         {"s": sid}).scalar() is True


def test_the_day_runs_from_the_last_attempt_even_with_no_answer(owner_engine):
    """Codex pass 4: Resend may take a late retry whose answer is lost; the day runs from that last attempt."""
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1, name="PS 1")
    assert _sweep(owner_engine, Resend(status=503)) == 0
    _age_claims(owner_engine, sid, 22, yesterday=True)
    assert _sweep(owner_engine, Resend(status=503)) == 0   # the 22 h retry: maybe delivered, no answer
    _age_claims(owner_engine, sid, 2, yesterday=False)     # the claim is now given up, 24 h old
    _assignment(owner_engine, sid, 2, name="PS 2")
    second = Resend()
    assert _sweep(owner_engine, second) == 0 and second.sent == []


def test_a_refused_retry_keeps_its_claim(owner_engine):
    """Only a first attempt's refusal proves nothing went; a retry follows one that may have been delivered."""
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    assert _sweep(owner_engine, Resend(status=503)) == 0
    assert _sweep(owner_engine, Resend(status=422)) == 0
    with owner_engine.connect() as c:
        assert c.execute(text("SELECT count(*) FROM missing_digests WHERE student_id = :s"), {"s": sid}).scalar() == 1


def test_a_claim_after_a_refused_one_goes_under_its_own_key(owner_engine):
    """Codex pass 5: a refused first attempt frees its day; the next claim must not reuse its idempotency key, or
    Resend may call the new email a repeat and StudyBuddy would mark it sent when it never went."""
    sid = _student(owner_engine)
    _watched(owner_engine, sid)
    _assignment(owner_engine, sid, 1)
    refused = Resend(status=422)
    assert _sweep(owner_engine, refused) == 0
    ok = Resend()
    assert _sweep(owner_engine, ok) == 1
    assert ok.sent[0]["key"] != refused.sent[0]["key"]
    assert ok.sent[0]["key"].startswith(f"studybuddy-missing-{sid}-")


def test_a_class_canvas_no_longer_lists_is_not_missing(owner_engine):
    """Whole-train review: ingest marks a class Canvas stopped listing inactive and keeps its old rows."""
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE enrolments SET active = false WHERE student_id = :s"), {"s": sid})
    assert _ids(owner_engine, sid) == []


def test_an_old_row_is_not_made_fresh_by_a_new_listing(owner_engine):
    """A class the latest listing could not read keeps its old rows; the listing's time must not vouch for them."""
    sid = _student(owner_engine)
    _assignment(owner_engine, sid, 1, read_ago=timedelta(hours=40))
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, payload, fetched_at) "
                       "VALUES (:s, 'extension_sync', 0, '{}', now())"), {"s": sid})
    assert _ids(owner_engine, sid) == []
