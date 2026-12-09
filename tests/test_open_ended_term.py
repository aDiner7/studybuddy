"""Courses whose term end is unknown get a rolling horizon, not a guess.

JTH-1022 starts 2026-08-31 and Ari does not know the last day. Canvas has no
course dates, no term dates and no calendar events, so there is nothing to infer
from. Emitting nothing is useless; inventing a December end asserts classes that
may not happen. A bounded window that the daily job keeps extending is honest on
both counts.
"""
from datetime import date

import pytest

from studybuddy.calendar_sync import PROVISIONAL_WEEKS, class_events
from studybuddy.extract.syllabus import SyllabusExtract

TODAY = date(2026, 8, 28)


def _extract(term_start="2026-08-31", term_end=None):
    return SyllabusExtract(
        course_name="Prayer Seminar", components=[], key_dates=[],
        term_start=term_start, term_end=term_end,
        meeting_times=[{"days": ["MO", "TU", "WE", "TH"], "start": "09:00", "end": "09:45"}],
    )


def test_unknown_end_still_produces_events():
    assert class_events(_extract(), "JTH-1022", today=TODAY)


def test_horizon_is_bounded_not_infinite():
    """Anchored on max(today, term_start): a term that has not begun yet gets a
    full window from its start, not one shortened by today's date."""
    from datetime import timedelta

    ev = class_events(_extract(), "JTH-1022", today=TODAY)[0]
    limit = date(2026, 8, 31) + timedelta(weeks=PROVISIONAL_WEEKS)
    assert f"UNTIL={limit:%Y%m%d}" in ev.rrule


def test_horizon_rolls_forward_as_time_passes():
    """The daily job re-runs, so a later 'today' extends the window. Without
    this the calendar quietly stops partway through the term."""
    early = class_events(_extract(), "JTH-1022", today=date(2026, 9, 1))[0]
    later = class_events(_extract(), "JTH-1022", today=date(2026, 10, 1))[0]
    assert early.rrule != later.rrule


def test_first_block_is_the_term_start_not_today():
    ev = class_events(_extract(), "JTH-1022", today=TODAY)[0]
    assert ev.start.strftime("%Y-%m-%d %H:%M") == "2026-08-31 09:00"


def test_the_event_says_it_is_provisional():
    """A block I cannot vouch for must say so where I will read it."""
    ev = class_events(_extract(), "JTH-1022", today=TODAY)[0]
    assert "provisional" in (ev.description or "").lower()


def test_a_known_end_is_never_overridden_by_the_horizon():
    ev = class_events(_extract(term_end="2026-12-23"), "X", today=TODAY)[0]
    assert "UNTIL=20261223" in ev.rrule
    assert "provisional" not in (ev.description or "").lower()


def test_no_term_start_still_produces_nothing():
    assert class_events(_extract(term_start=None), "X", today=TODAY) == []
