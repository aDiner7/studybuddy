"""Placing a lecture recording into the right course.

A recording has no idea which class it captured. The tool does: it holds every
class session for the term with exact times. So a recording is placed by WHEN
it happened. These tests pin the rule, and especially pin the refusals -- a
recording filed under the wrong course puts one lecture's notes into another
course's material, and nothing downstream would catch it.
"""
from datetime import datetime, timedelta

from studybuddy.calendar_sync import CalendarEvent
from studybuddy.lectures import (
    EARLY_TOLERANCE, Recording, match_all, match_recording, week_of,
)


def _session(code, start, minutes=75, name="Some Course"):
    return CalendarEvent(uid=f"u-{code}-{start:%Y%m%d%H%M}",
                         summary=f"{code} — {name}",
                         start=start, end=start + timedelta(minutes=minutes),
                         location="BH-203")


PHY = _session("PHY-1021", datetime(2026, 9, 2, 16, 30), name="The Physical Universe")
JTH = _session("JTH-1022", datetime(2026, 9, 2, 9, 0), 55, name="Prayer Seminar")


def _rec(when, title="Lecture"):
    return Recording("n1", title, when)


def test_a_recording_started_at_the_bell_is_placed():
    m = match_recording(_rec(datetime(2026, 9, 2, 16, 30)), [PHY, JTH])
    assert m.course == "PHY-1021"
    assert m.reason == "started inside this scheduled block"


def test_starting_late_still_counts():
    """Students start the recording after sitting down."""
    m = match_recording(_rec(datetime(2026, 9, 2, 16, 40)), [PHY, JTH])
    assert m.course == "PHY-1021"


def test_starting_a_little_early_still_counts():
    m = match_recording(_rec(datetime(2026, 9, 2, 16, 30) - EARLY_TOLERANCE), [PHY])
    assert m.course == "PHY-1021"


def test_a_recording_well_outside_any_class_is_not_a_lecture():
    """Most recordings on the phone are ordinary meetings. Refusing is the common,
    correct outcome."""
    assert match_recording(_rec(datetime(2026, 9, 2, 21, 0)), [PHY, JTH]) is None


def test_a_recording_starting_after_the_class_ended_is_refused():
    """It is the NEXT class, not this one. Allowing slack past the end made
    POL-1101 (15:00-16:15) a candidate for a 16:32 recording that plainly
    belonged to PHY-1021 -- found on the real timetable, 2026-08-29."""
    assert match_recording(_rec(PHY.end + timedelta(minutes=1)), [PHY]) is None


def test_back_to_back_classes_do_not_look_like_a_clash():
    """The real failing case: POL-1101 ends 16:15, PHY-1021 starts 16:30."""
    pol = _session("POL-1101", datetime(2026, 9, 2, 15, 0), 75)
    m = match_recording(_rec(datetime(2026, 9, 2, 16, 32)), [pol, PHY])
    assert m is not None and m.course == "PHY-1021"


def test_starting_most_of_the_way_through_still_counts():
    m = match_recording(_rec(PHY.end - timedelta(minutes=1)), [PHY])
    assert m.course == "PHY-1021"


def test_the_right_course_is_chosen_when_two_classes_run_the_same_day():
    m = match_recording(_rec(datetime(2026, 9, 2, 9, 5)), [PHY, JTH])
    assert m.course == "JTH-1022"


def test_overlapping_blocks_are_refused_unless_the_title_names_one():
    """A timetable clash must not be resolved by guessing."""
    clash = _session("COM-1320", datetime(2026, 9, 2, 16, 30))
    assert match_recording(_rec(datetime(2026, 9, 2, 16, 35)), [PHY, clash]) is None


def test_an_overlapping_clash_is_resolved_when_the_title_names_the_course():
    clash = _session("COM-1320", datetime(2026, 9, 2, 16, 30))
    m = match_recording(_rec(datetime(2026, 9, 2, 16, 35), "PHY 1021 lecture"),
                        [PHY, clash])
    assert m.course == "PHY-1021"
    assert "title named the course" in m.reason


def test_a_title_naming_both_courses_is_still_refused():
    clash = _session("COM-1320", datetime(2026, 9, 2, 16, 30))
    assert match_recording(_rec(datetime(2026, 9, 2, 16, 35), "PHY1021 and COM1320"),
                           [PHY, clash]) is None


def test_all_day_events_are_never_matched():
    """Deadline banners are all-day; a recording is not a deadline."""
    banner = CalendarEvent(uid="d1", summary="PHY-1021 — Essay due",
                           start=datetime(2026, 9, 2, 0, 0),
                           end=datetime(2026, 9, 3, 0, 0), all_day=True)
    assert match_recording(_rec(datetime(2026, 9, 2, 12, 0)), [banner]) is None


def test_the_week_key_matches_how_notes_are_filed():
    """data/notes/ is keyed on the Monday of that week."""
    m = match_recording(_rec(datetime(2026, 9, 2, 16, 30)), [PHY])
    assert m.week == "2026-08-31"          # Wed 2 Sep -> Mon 31 Aug
    assert week_of(datetime(2026, 8, 31, 9, 0)) == "2026-08-31"


def test_unmatched_recordings_are_returned_not_dropped():
    """An unplaceable recording might be a class whose schedule is missing."""
    lecture = _rec(datetime(2026, 9, 2, 16, 30))
    meeting = _rec(datetime(2026, 9, 2, 21, 0), "Coffee chat")
    matched, unmatched = match_all([lecture, meeting], [PHY])
    assert [m.course for m in matched] == ["PHY-1021"]
    assert [r.title for r in unmatched] == ["Coffee chat"]
