"""Schedule swap days: a Wednesday that runs Monday's timetable.

Holidays were the easy half. YU also swaps timetables -- "Monday classes meet"
on a Wednesday, "Friday classes meet" on a Tuesday. A day-off model cannot see
these, and on 2026-09-22 that silently put a full day of six classes on the
calendar that do not happen: none of Ari's courses meet on a Friday.

The rule: on a swap day a course meets if the SWAPPED weekday is in its meeting
days, not the actual weekday.
"""
from datetime import date

import pytest

from studybuddy.schedule import session_dates

START, END = date(2026, 8, 31), date(2026, 12, 23)


def gen(days, skip=None, swaps=None):
    return session_dates(days, START, END, skip or set(), swaps or {})


def test_friday_swap_removes_a_tuesday_class():
    """2026-09-22 is a Tuesday running a FRIDAY timetable. A Tue/Thu course does
    not meet -- this is the exact bug the audit caught."""
    assert "2026-09-22" not in gen(["TU", "TH"], swaps={"2026-09-22": "FR"})


def test_friday_swap_keeps_a_friday_class():
    assert "2026-09-22" in gen(["FR"], swaps={"2026-09-22": "FR"})


def test_monday_swap_keeps_a_monday_course_on_a_wednesday():
    """2026-09-16 is a Wednesday running a MONDAY timetable."""
    assert "2026-09-16" in gen(["MO", "WE"], swaps={"2026-09-16": "MO"})


def test_monday_swap_removes_a_tuesday_thursday_course():
    assert "2026-09-16" not in gen(["TU", "TH"], swaps={"2026-09-16": "MO"})


def test_monday_swap_adds_a_monday_only_course_to_a_wednesday():
    """A Monday-only course gains a session it would otherwise never have."""
    assert "2026-09-16" in gen(["MO"], swaps={"2026-09-16": "MO"})


def test_a_holiday_beats_a_swap():
    """If a day is both excluded and swapped, no class happens. Do not
    resurrect a class on a yom tov through a swap rule."""
    out = gen(["MO"], skip={"2026-09-21"}, swaps={"2026-09-21": "MO"})
    assert "2026-09-21" not in out


def test_normal_days_are_unaffected_by_swaps_elsewhere():
    out = gen(["TU", "TH"], swaps={"2026-09-22": "FR"})
    assert "2026-09-24" in out and "2026-09-15" in out


def test_no_swaps_behaves_exactly_as_before():
    plain = gen(["MO", "WE"])
    assert "2026-08-31" in plain and "2026-09-02" in plain
    assert all(date.fromisoformat(d).weekday() in (0, 2) for d in plain)
