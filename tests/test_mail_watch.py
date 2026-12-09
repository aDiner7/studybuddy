"""School mail triage.

mail.py was written and its token authorised on 2026-08-27, then wired into
nothing -- verified 2026-08-29 against both the launchd wrapper and the
scheduled task. These tests cover the half that decides what is worth telling
Ari about, which is the half that has to be right.

Everything here is offline: classification is keyword-based on purpose, so the
7am job needs no API key and behaves identically every run.
"""
import json

import pytest

from studybuddy.mail import (
    MailItem, classify, course_mail_query, fetch_recent, header, load_seen,
    new_items, save_seen, to_item,
)


@pytest.mark.parametrize("subject,expected", [
    ("Midterm moved to November 3", "EXAM"),
    ("No class Thursday", "SCHEDULE"),
    ("PHY 1021 room change to Belfer 218", "SCHEDULE"),
    ("Deadline extended to Friday", "DEADLINE"),
    ("Problem set 2 posted", "ASSIGNMENT"),
    # A real subject the first live run wrongly ignored, 2026-08-29.
    ("[Adminwilf] Fall 2026 Schedules and Room Assignments", "SCHEDULE"),
])
def test_course_news_is_categorised(subject, expected):
    assert classify(subject) == expected


@pytest.mark.parametrize("subject", [
    "Dining hall hours for Labor Day",
    "Your library account",
    "Student council elections",
    # Real subjects from the same live run. "Schedules" alone must NOT trigger,
    # or careers and events mail drowns the signal.
    "Get Career Fair Ready: Drop-In Hours Starting Tomorrow",
    "Registration Now Open: Fall 2026 Tech Meet & Greet",
    "Upcoming SGC Events & Opportunities",
])
def test_mail_that_is_not_course_news_is_ignored(subject):
    """The common case. A watch that reports everything gets ignored."""
    assert classify(subject) is None


def test_an_exam_date_outranks_a_generic_assignment_mention():
    """Order matters: this email is about the exam, not about homework."""
    assert classify("Final exam format", "no homework that week") == "EXAM"


def test_the_body_snippet_is_NOT_searched():
    """SUPERSEDES an earlier assertion that the snippet is searched too.

    It was, and that is what let two careers blasts into "about a class" --
    measured, not assumed: of 25 real messages the snippet was the ONLY
    reason for a category twice, and both times wrongly. A bland subject with
    the news in the body is the case this gives up, and it did not occur once
    in a month of real mail.
    """
    assert classify("Re: tomorrow", "class is cancelled") is None


def test_the_query_is_narrow_by_construction():
    """An automated job on a personal inbox is constrained by the query, not
    by good intentions."""
    q = course_mail_query(days=14)
    assert "from:yu.edu" in q and "from:mail.yu.edu" in q
    assert "newer_than:14d" in q


def _item(mid, cat="EXAM", received="2026-08-29"):
    return MailItem(mid, "prof@yu.edu", "s", received, cat)


def test_already_reported_mail_is_not_reported_again():
    seen = {"m1"}
    fresh = new_items([_item("m1"), _item("m2")], seen)
    assert [i.message_id for i in fresh] == ["m2"]


def test_uncategorised_mail_never_reaches_the_report():
    fresh = new_items([_item("m1", cat=None)], set())
    assert fresh == []


def test_newest_first():
    """RFC-2822 dates, which is what a Gmail `Date:` header actually is. The
    fixture used ISO strings, and the sort compared the raw string -- so it
    passed on ISO and was wrong on every real message, where "Wed, 2 Sep"
    sorts against "Mon, 31 Aug" by W against M."""
    fresh = new_items([_item("old", received="Sat, 1 Aug 2026 09:00:00 -0400"),
                       _item("new", received="Sat, 29 Aug 2026 09:00:00 -0400")],
                      set())
    assert [i.message_id for i in fresh] == ["new", "old"]


def test_newest_first_when_the_weekday_letters_disagree_with_the_dates():
    """The exact shape that was broken: M before W alphabetically, 31 Aug
    before 2 Sep chronologically."""
    fresh = new_items([_item("aug31", received="Mon, 31 Aug 2026 08:00:00 -0400"),
                       _item("sep2", received="Wed, 2 Sep 2026 10:00:00 -0400")],
                      set())
    assert [i.message_id for i in fresh] == ["sep2", "aug31"]


def test_seen_ids_survive_a_round_trip(tmp_path):
    path = tmp_path / "seen.json"
    save_seen({"a", "b"}, path=path)
    assert load_seen(path) == {"a", "b"}


def test_a_corrupt_state_file_means_nothing_seen_not_a_crash(tmp_path):
    """A 7am job must not die because a cache file was truncated."""
    path = tmp_path / "seen.json"
    path.write_text("{not json")
    assert load_seen(path) == set()


def test_the_state_file_is_bounded(tmp_path):
    path = tmp_path / "seen.json"
    save_seen({f"m{i:04d}" for i in range(50)}, path=path, keep=10)
    assert len(json.loads(path.read_text())["seen"]) == 10


def test_only_ids_are_persisted(tmp_path):
    """Never keep a local copy of an inbox: ids are all dedup needs."""
    path = tmp_path / "seen.json"
    save_seen({"m1"}, path=path)
    stored = json.loads(path.read_text())
    assert list(stored) == ["seen"] and stored["seen"] == ["m1"]


def test_headers_are_read_case_insensitively():
    payload = {"headers": [{"name": "subject", "value": "Exam"}]}
    assert header(payload, "Subject") == "Exam"
    assert header(payload, "Missing") == ""


def test_a_gmail_message_reduces_to_an_item():
    message = {
        # The category must come from the SUBJECT: this fixture used to
        # carry a bland subject and put "the room has changed" in the
        # snippet, which no longer classifies.
        "id": "abc", "snippet": "the room has changed",
        "payload": {"headers": [
            {"name": "Subject", "value": "PHY 1021 room has changed"},
            {"name": "From", "value": "prof@yu.edu"},
            {"name": "Date", "value": "Fri, 29 Aug 2026 07:00:00 -0400"},
        ]},
    }
    item = to_item(message)
    assert item.message_id == "abc"
    assert item.sender == "prof@yu.edu"
    assert item.category == "SCHEDULE"


class FakeGmail:
    """Records the format asked for, so 'bodies are never fetched' is testable."""

    def __init__(self):
        self.formats = []

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, **kw):
        return _Exec({"messages": [{"id": "m1"}]})

    def get(self, **kw):
        self.formats.append(kw.get("format"))
        # Subject carries the news, because that is what classify() reads.
        return _Exec({"id": "m1", "snippet": "see below",
                      "payload": {"headers": [
                          {"name": "Subject",
                           "value": "Tomorrow: class cancelled"}]}})


class _Exec:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


def test_fetch_never_requests_message_bodies():
    svc = FakeGmail()
    items = fetch_recent(svc, "q")
    assert svc.formats == ["metadata"], "the watch must not download bodies"
    assert items[0].category == "SCHEDULE"


# ----------------------------------------------- the subject, not the body

def test_a_careers_blast_is_not_course_mail_because_its_BODY_says_room():
    """Measured against the real inbox: of 25 messages, exactly TWO were
    classified only because of the body snippet, and both were careers events
    -- "TONIGHT: Fall 2026 Tech Meet & Greet" and its follow-up. Zero real
    course mail came from the snippet.

    The cost of the false positive was not cosmetic. A classified message
    keeps the FULL 14-day window while everything else is dropped after 3, so
    a careers blast promoted itself into "about a class" and sat above the
    registrar's mail for a fortnight. That is the crowding the panel exists
    to prevent.
    """
    subject = "TONIGHT: Fall 2026 Tech Meet & Greet"
    snippet = ("Join us in the Weissberg Commons. The room assignment has "
               "changed, see below.")
    assert classify(subject, snippet) is None


def test_a_real_room_change_still_classifies_from_its_subject():
    assert classify("[Adminwilf] Fall 2026 Schedules and Room Assignments",
                    "") == "SCHEDULE"


def test_the_snippet_cannot_promote_any_category():
    for snippet, would_be in (("the exam is on Tuesday", "EXAM"),
                              ("the deadline moved", "DEADLINE"),
                              ("your assignment is posted", "ASSIGNMENT"),
                              ("class is cancelled", "SCHEDULE")):
        assert classify("Weekly newsletter", snippet) is None, would_be
