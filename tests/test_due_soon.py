"""Which deadlines are close enough to be worth shouting about.

Ari asked for a red block on anything due inside a week. The decision is a
pure function rather than a formatting detail because the page renders Due
next TWICE -- baked in Python, then live from the calendar -- and a rule
implemented in one renderer and not the other is the recurring bug on this
page. The JS mirror lives in build_dashboard.LIVE_JS and is checked by
tests/test_live_render.py against the real script.
"""
from __future__ import annotations

from datetime import date, timedelta

from studybuddy.dashboard import due_countdown, is_due_soon

TODAY = date(2026, 9, 2)


def test_due_today_is_urgent():
    assert is_due_soon(date(2026, 9, 2), TODAY)


def test_due_tomorrow_is_urgent():
    assert is_due_soon(date(2026, 9, 3), TODAY)


def test_the_seventh_day_is_inside_the_window():
    """"Within the next seven days" counts the seventh. Excluding it would
    mean a deadline goes red only on the morning it becomes six days out,
    which is a day of warning silently lost."""
    assert is_due_soon(date(2026, 9, 9), TODAY)


def test_the_eighth_day_is_outside_it():
    assert not is_due_soon(date(2026, 9, 10), TODAY)


def test_something_already_past_is_urgent():
    """Due next filters to today onward, so this should not arise -- but a
    deadline that slipped past must never render as the calm case."""
    assert is_due_soon(date(2026, 9, 1), TODAY)


def test_the_window_is_configurable_but_defaults_to_a_week():
    assert is_due_soon(date(2026, 9, 5), TODAY, window=2) is False
    assert is_due_soon(date(2026, 9, 5), TODAY, window=3) is True


def test_the_countdown_names_today_and_tomorrow_in_words():
    """"in 0 days" is not something anyone says, and "in 1 day" reads as a
    number to decode where "tomorrow" is read at a glance."""
    assert due_countdown(date(2026, 9, 2), TODAY) == "today"
    assert due_countdown(date(2026, 9, 3), TODAY) == "tomorrow"


def test_the_countdown_counts_days_after_that():
    assert due_countdown(date(2026, 9, 5), TODAY) == "in 3 days"
    assert due_countdown(date(2026, 9, 9), TODAY) == "in 7 days"


def test_the_countdown_says_overdue_rather_than_a_negative_number():
    assert due_countdown(date(2026, 9, 1), TODAY) == "overdue"


def test_the_countdown_is_the_non_colour_cue():
    """The red block must not be the only signal: colour alone fails anyone
    who cannot see it, and fails a printed page. Every urgent row carries
    this text, so the countdown is never empty inside the window."""
    for offset in range(0, 8):
        due = date(2026, 9, 2 + offset) if offset < 29 else None
        assert due_countdown(due, TODAY).strip()


# ---- the three tiers of red ---------------------------------------------------
#
# Ari, 2026-09-02: due today should be red; due in the next two days less red;
# due in three to seven days a different colour again, red fading to orange.
# The tier is a pure function for the same reason is_due_soon() is: Due next
# renders twice, and a colour rule in one renderer and not the other is the
# recurring bug on this page.

from studybuddy.dashboard import due_tier  # noqa: E402


def test_today_is_the_hottest_tier():
    assert due_tier(date(2026, 9, 2), TODAY) == "now"


def test_overdue_is_as_hot_as_today():
    assert due_tier(date(2026, 9, 1), TODAY) == "now"


def test_tomorrow_and_the_day_after_are_the_middle_tier():
    assert due_tier(date(2026, 9, 3), TODAY) == "near"
    assert due_tier(date(2026, 9, 4), TODAY) == "near"


def test_three_to_seven_days_are_the_coolest_tier():
    assert due_tier(date(2026, 9, 5), TODAY) == "week"
    assert due_tier(date(2026, 9, 9), TODAY) == "week"


def test_past_the_week_there_is_no_tier():
    assert due_tier(date(2026, 9, 10), TODAY) is None


def test_the_tier_agrees_with_is_due_soon():
    for n in range(-2, 12):
        d = date(2026, 9, 2) + timedelta(days=n)
        assert (due_tier(d, TODAY) is not None) == is_due_soon(d, TODAY), n
