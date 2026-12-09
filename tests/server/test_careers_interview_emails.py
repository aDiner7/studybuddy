"""The two emails around an interview (plan 2026-10-13, step 14): a scheduling reply first in the week when the invite
sets no time, a thank-you to each interviewer the day after; each offered once, never after a rejection or an offer;
both drafts the student sends, and measured."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from studybuddy_server import careers_mcp
from studybuddy_server.db import student_scope
from tests.server.test_careers_form import _careers_call
from tests.server.test_careers_warm import _job, _student
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def _mark(app_engine, sid, **args):
    out, err = _careers_call(app_engine, sid, "careers_mark", {"lead_key": "p:a", **args})
    assert not err, out
    return out


def _emails(app_engine, sid):
    week, err = _careers_call(app_engine, sid, "careers_read", {"what": "week"})
    assert not err, week
    return [(i["do"], i.get("person")) for i in week["interviews"]], week


def test_an_invite_with_no_time_asks_for_a_reply_first_and_a_held_interview_for_thanks(client, app_engine):
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:a", "Analyst", "Acme")
    now = datetime.now(timezone.utc)
    _mark(app_engine, sid, mark="interview", sender="recruiting@acme.com", subject="Pick a time",
          received=(now - timedelta(hours=3)).isoformat())
    got, week = _emails(app_engine, sid)
    assert got == [("reply_to_schedule", None)] and week["minutes"] >= careers_mcp.EMAIL_MINUTES
    assert "Do `interviews` first" in week["note"]
    _careers_call(app_engine, sid, "careers_interview_email", {"lead_key": "p:a", "kind": "schedule", "status": "drafted"})
    assert _emails(app_engine, sid)[0] == []                                   # offered once
    # The time is set and the names read: the day after, one thank-you each, never guessed.
    _mark(app_engine, sid, mark="interview", interview_at=(now - timedelta(hours=26)).isoformat(),
          **{"with": ["Dana Levi", "Sam Rao", "Dana  Levi"]})
    assert _emails(app_engine, sid)[0] == [("thank_you", "Dana Levi"), ("thank_you", "Sam Rao")]
    out, err = _careers_call(app_engine, sid, "careers_interview_email",
                             {"lead_key": "p:a", "kind": "thanks", "person": "Dana Levi", "status": "sent"})
    assert not err, out
    assert _emails(app_engine, sid)[0] == [("thank_you", "Sam Rao")]
    # A rejection ends it.
    _mark(app_engine, sid, mark="rejected")
    assert _emails(app_engine, sid)[0] == []


def test_the_marks_and_records_refuse_what_is_not_theirs(client, app_engine):
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:a", "Analyst", "Acme")
    for bad in ({"mark": "rejected", "interview_at": "2026-10-20T10:00:00Z"}, {"mark": "interview", "interview_at": "soon"},
                {"mark": "interview", "with": ["x"] * 6}, {"mark": "interview", "with": [""]}):
        out, err = _careers_call(app_engine, sid, "careers_mark", {"lead_key": "p:a", **bad})
        assert err, bad
    for bad in ({"kind": "thanks", "status": "sent"}, {"kind": "schedule", "status": "maybe"},
                {"kind": "schedule", "status": "sent"}):                     # no interview is marked yet
        out, err = _careers_call(app_engine, sid, "careers_interview_email", {"lead_key": "p:a", **bad})
        assert err, bad


def test_sent_emails_count_their_minutes_and_split_offers_by_a_thank_you(client, app_engine):
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:a", "Analyst", "Acme")
    now = datetime.now(timezone.utc)
    _mark(app_engine, sid, mark="interview", interview_at=(now - timedelta(hours=26)).isoformat(), **{"with": ["Dana"]})
    with student_scope(app_engine, sid) as c:
        before = careers_mcp.results(c, sid)
    _careers_call(app_engine, sid, "careers_interview_email",
                  {"lead_key": "p:a", "kind": "thanks", "person": "Dana", "status": "sent"})
    _mark(app_engine, sid, mark="offer")
    with student_scope(app_engine, sid) as c:
        after = careers_mcp.results(c, sid)
    assert after["minutes"] == before["minutes"] + careers_mcp.EMAIL_MINUTES
    assert after["thank_you"] == {"yes": {"interviews": 1, "offers": 1}}


def test_the_students_word_a_newer_invite_and_a_stated_zone_set_the_slot(client, app_engine):
    """Codex, PR 230: a time with no offset is refused; an older invite read again does not rewind a rescheduled
    slot; the student's slot and names win over the agent's."""
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:a", "Analyst", "Acme")
    now = datetime.now(timezone.utc)
    out, err = _careers_call(app_engine, sid, "careers_mark", {"lead_key": "p:a", "mark": "interview",
                                                               "interview_at": "2026-10-20T10:00:00"})
    assert err and "offset" in out
    # The rescheduled invite came last; the first one, read again, does not move the slot back.
    _mark(app_engine, sid, mark="interview", interview_at=(now - timedelta(hours=26)).isoformat(),
          received=(now - timedelta(days=1)).isoformat(), **{"with": ["Wrong Person"]})
    _mark(app_engine, sid, mark="interview", interview_at=(now - timedelta(days=9)).isoformat(),
          received=(now - timedelta(days=5)).isoformat(), sender="old@acme.com", **{"with": ["Old Name"]})
    with student_scope(app_engine, sid) as c:              # the older invite took neither the thread nor the names
        row = c.execute(text("SELECT sender, interviewers FROM job_outcomes WHERE by_whom = 'agent'")).one()
    assert row.sender != "old@acme.com" and row.interviewers == ["Wrong Person"]
    assert _emails(app_engine, sid)[0] == [("thank_you", "Wrong Person")]
    # The student says who it was with, and when: theirs wins.
    _mark(app_engine, sid, mark="interview", by="student", interview_at=(now - timedelta(hours=30)).isoformat(),
          **{"with": ["Wrong Person"]})
    _mark(app_engine, sid, mark="interview", by="student", **{"with": ["Dana Levi"]})      # corrected: replaced
    assert _emails(app_engine, sid)[0] == [("thank_you", "Dana Levi")]
    # Not while the interview may still be on: the day after, only.
    _mark(app_engine, sid, mark="interview", by="student", interview_at=(now - timedelta(minutes=5)).isoformat())
    assert _emails(app_engine, sid)[0] == []


def test_a_thank_you_sent_after_the_offer_is_not_counted_as_winning_it(client, app_engine):
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:a", "Analyst", "Acme")
    now = datetime.now(timezone.utc)
    _mark(app_engine, sid, mark="interview", interview_at=(now - timedelta(hours=26)).isoformat(), **{"with": ["Dana"]})
    _mark(app_engine, sid, mark="offer")
    _careers_call(app_engine, sid, "careers_interview_email",
                  {"lead_key": "p:a", "kind": "thanks", "person": "Dana", "status": "sent"})
    with student_scope(app_engine, sid) as c:
        assert careers_mcp.results(c, sid)["thank_you"] == {"no": {"interviews": 1, "offers": 1}}


def test_the_student_saying_nothing_came_or_no_one_ends_the_offers(client, app_engine):
    """Codex, PR 230 pass 3: the student's "none" overrules the agent's interview, and an empty `with` clears names."""
    token, sid = _student(client, app_engine, apps=2, messages=0)
    _job(app_engine, sid, "p:a", "Analyst", "Acme")
    now = datetime.now(timezone.utc)
    _mark(app_engine, sid, mark="interview", interview_at=(now - timedelta(hours=26)).isoformat(),
          received=(now - timedelta(days=2)).isoformat(), **{"with": ["Wrong Person"]})
    assert _emails(app_engine, sid)[0] == [("thank_you", "Wrong Person")]
    _mark(app_engine, sid, mark="interview", **{"with": []})
    assert _emails(app_engine, sid)[0] == []
    _mark(app_engine, sid, mark="interview", **{"with": ["Dana"]})
    assert _emails(app_engine, sid)[0] == [("thank_you", "Dana")]
    _mark(app_engine, sid, mark="none", by="student")
    assert _emails(app_engine, sid)[0] == []
