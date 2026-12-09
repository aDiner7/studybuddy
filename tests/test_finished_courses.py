"""Finished courses produce no calendar blocks.

MAT-1160 ended in Fall 2025 but still had complete meeting times, so the fill
happily wrote it onto a 2026 calendar. The fix is a rule, not deleting the
extract -- the extract is still true and still useful for grading data.
"""
import pytest
from datetime import date

from studybuddy.calendar_sync import class_events, in_term, is_finished
from studybuddy.extract.syllabus import SyllabusExtract

TODAY = date(2026, 8, 28)


def _extract(term_end, term_start="2025-08-26"):
    return SyllabusExtract(
        course_name="X", components=[{"name": "F", "weight_pct": 100.0}], key_dates=[],
        term_start=term_start, term_end=term_end,
        meeting_times=[{"days": ["TU"], "start": "15:00", "end": "16:15"}],
    )


def test_course_whose_term_ended_is_finished():
    assert is_finished(_extract("2026-01-01"), TODAY)


def test_course_whose_term_ends_later_is_not_finished():
    assert not is_finished(_extract("2026-12-23", "2026-08-31"), TODAY)


def test_course_ending_today_is_not_finished():
    """The last class still happens today -- do not hide it."""
    assert not is_finished(_extract("2026-08-28"), TODAY)


def test_extract_without_a_term_end_is_not_assumed_finished():
    """MAT-1412 has no term dates. Unknown is not the same as over."""
    assert not is_finished(_extract(None), TODAY)


def test_finished_course_yields_no_events():
    assert class_events(_extract("2026-01-01"), "MAT-1160", today=TODAY) == []


def test_current_course_still_yields_events():
    e = _extract("2026-12-23", "2026-08-31")
    assert class_events(e, "PHY-1021", today=TODAY)


def test_today_defaults_to_the_real_date_when_not_passed():
    """Callers that do not care should still get the filtering."""
    assert class_events(_extract("2020-01-01"), "OLD") == []


# ------------------------------------------------------------ in_term

def _no_meetings(term_start, term_end):
    return SyllabusExtract(
        course_name="Hebrew", components=[], key_dates=[], term_start=term_start, term_end=term_end,
        meeting_times=[],
    )


def test_a_dated_unfinished_course_is_in_term_without_any_meeting_times():
    """HES-1040: registered, 2.5 credits, and the registrar publishes no
    meeting times. It produces no calendar block and is still a class."""
    extract = _no_meetings("2026-08-31", "2027-01-05")
    assert class_events(extract, "HES-1040", today=date(2026, 9, 5)) == []
    assert in_term(extract, today=date(2026, 9, 5))


def test_a_finished_course_is_not_in_term():
    assert not in_term(_no_meetings("2025-08-26", "2026-01-01"), today=date(2026, 9, 5))


def test_an_undated_extract_is_not_in_term():
    """Syllabus-only extracts from past terms carry no dates; unknown is not current."""
    assert not in_term(_no_meetings(None, None), today=date(2026, 9, 5))
    assert not in_term(_no_meetings("2026-08-31", None), today=date(2026, 9, 5))
