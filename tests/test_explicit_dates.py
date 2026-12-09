"""Explicit class dates beat a weekly recurrence.

PHY-1021's syllabus lists all 28 class dates. A naive FREQ=WEEKLY;BYDAY=MO,WE
rule over the same span invents 7 classes that do not exist (2026-09-07 through
2026-10-05, the holiday break). When a syllabus states the dates, use them.
"""
from datetime import date

import pytest

from studybuddy.calendar_sync import class_events, to_ics
from studybuddy.extract.syllabus import MeetingTime, SyllabusExtract, review_flags

# These fixtures use past terms on purpose; pin "today" inside them so the
# finished-course filter does not turn every geometry test into a date test.
PINNED_TODAY = date(2025, 9, 1)


def _extract(**kw):
    base = dict(
        course_name="Physics", components=[{"name": "X", "weight_pct": 100.0}], key_dates=[],
        term_start="2026-08-31", term_end="2026-12-23",
    )
    base.update(kw)
    return SyllabusExtract(**base)


def _mt(**kw):
    base = dict(days=["MO", "WE"], start="16:30", end="17:45", room="BH-203")
    base.update(kw)
    return MeetingTime(**base)


def test_explicit_dates_produce_one_event_each_and_no_recurrence():
    e = _extract(meeting_times=[_mt(dates=["2026-08-31", "2026-09-02", "2026-09-09"])])
    events = class_events(e, "PHY-1021", today=PINNED_TODAY)
    assert len(events) == 3
    assert all(ev.rrule is None for ev in events)


def test_explicit_dates_skip_the_holiday_gap():
    """The whole point: 2026-09-07 is a Monday inside the span and must NOT
    appear, because the syllabus does not list it."""
    e = _extract(meeting_times=[_mt(dates=["2026-09-02", "2026-09-09"])])
    days = {ev.start.date().isoformat() for ev in class_events(e, "PHY-1021", today=PINNED_TODAY)}
    assert "2026-09-07" not in days


def test_explicit_dates_keep_the_clock_time_and_room():
    e = _extract(meeting_times=[_mt(dates=["2026-08-31"])])
    ev = class_events(e, "PHY-1021", today=PINNED_TODAY)[0]
    assert ev.start.strftime("%Y-%m-%d %H:%M") == "2026-08-31 16:30"
    assert ev.end.strftime("%H:%M") == "17:45"
    assert ev.location == "BH-203"


def test_each_dated_event_has_its_own_stable_uid():
    e = _extract(meeting_times=[_mt(dates=["2026-08-31", "2026-09-02"])])
    uids = [ev.uid for ev in class_events(e, "PHY-1021", today=PINNED_TODAY)]
    assert len(set(uids)) == 2
    assert uids == [ev.uid for ev in class_events(e, "PHY-1021", today=PINNED_TODAY)]   # stable


def test_a_date_whose_weekday_contradicts_the_stated_days_is_flagged():
    """PHY-1021 lists '09/22, W' but 2026-09-22 is a Tuesday. Keep the date as
    written -- the instructor may genuinely mean that day -- but say so."""
    e = _extract(meeting_times=[_mt(dates=["2026-09-22"])])
    assert any("2026-09-22" in f and "Tuesday" in f for f in review_flags(e))


def test_dates_matching_the_stated_days_are_not_flagged():
    e = _extract(meeting_times=[_mt(dates=["2026-08-31", "2026-09-02"])])
    assert review_flags(e) == []


def test_recurrence_still_used_when_no_dates_are_given():
    e = _extract(meeting_times=[_mt()])
    events = class_events(e, "MAT-1160", today=PINNED_TODAY)
    assert len(events) == 1 and events[0].rrule


def test_ics_emits_every_dated_event():
    e = _extract(meeting_times=[_mt(dates=["2026-08-31", "2026-09-02"])])
    assert to_ics(class_events(e, "PHY-1021", today=PINNED_TODAY)).count("BEGIN:VEVENT") == 2
