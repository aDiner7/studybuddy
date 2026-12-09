"""Sunset and the Shabbat window.

A fixed clock time will not do: New York sunset moves from about 19:45 in early
September to about 16:30 in late December. Getting it wrong means either
scheduling study during Shabbat or needlessly blocking a free winter evening,
so the arithmetic is checked against published values rather than trusted.
"""
from datetime import date, datetime, timedelta

import pytest

from studybuddy.shabbat import (
    is_shabbat, overlaps_shabbat, shabbat_window, sunset,
)

# Published New York sunset times. Four minutes of tolerance: the algorithm
# ignores elevation and local refraction and lands within about three minutes,
# which is far inside the 18-minute candle-lighting margin -- and shabbat.py
# adds a further five-minute safety band at each end so any error can only
# lengthen the window, never shorten it.
PUBLISHED = [
    (date(2026, 6, 21), "20:31"),   # solstice, latest
    (date(2026, 9, 4), "19:22"),
    (date(2026, 10, 2), "18:35"),
    (date(2026, 11, 6), "16:44"),   # after the DST change
    (date(2026, 12, 18), "16:31"),  # near the earliest
]


@pytest.mark.parametrize("day,expected", PUBLISHED)
def test_sunset_matches_published_new_york_times(day, expected):
    got = sunset(day)
    want = datetime.combine(day, datetime.strptime(expected, "%H:%M").time())
    assert abs((got - want).total_seconds()) <= 240, f"{got:%H:%M} vs {expected}"


def test_sunset_lands_on_the_day_asked_for():
    """An earlier version was 12 hours out, which pushed sunset onto the next
    calendar day and made the whole Shabbat window wrong."""
    for day, _ in PUBLISHED:
        assert sunset(day).date() == day


def test_the_dst_change_is_handled():
    """Late October is EDT, mid-November is EST. A one-hour error here would
    put an entire Friday evening on the wrong side of candle lighting."""
    october = sunset(date(2026, 10, 30))
    november = sunset(date(2026, 11, 13))
    assert october.hour == 17 and november.hour == 16


def test_the_window_runs_friday_evening_to_saturday_night():
    start, end = shabbat_window(date(2026, 9, 4))     # a Friday
    assert start.weekday() == 4 and end.weekday() == 5
    assert start < end and (end - start) < timedelta(hours=30)


def test_candle_lighting_precedes_sunset_and_nightfall_follows_it():
    friday = date(2026, 9, 4)
    start, end = shabbat_window(friday)
    assert start < sunset(friday)
    assert end > sunset(friday + timedelta(days=1))


def test_any_weekday_resolves_to_that_weeks_shabbat():
    """Asking on a Tuesday must give the Shabbat at the end of that week."""
    for day in range(1, 5):                            # Mon-Thu
        start, _ = shabbat_window(date(2026, 8, 31) + timedelta(days=day - 1))
        assert start.weekday() == 4


def test_friday_night_is_shabbat_and_friday_afternoon_is_not():
    friday = date(2026, 9, 4)
    assert is_shabbat(datetime.combine(friday, datetime.min.time()) + timedelta(hours=21))
    assert not is_shabbat(datetime.combine(friday, datetime.min.time()) + timedelta(hours=14))


def test_saturday_morning_belongs_to_the_shabbat_that_began_the_day_before():
    """The window starts on Friday, so a Saturday-morning check must look back
    a week as well as forward."""
    saturday = datetime(2026, 9, 5, 10, 0)
    assert is_shabbat(saturday)


def test_saturday_night_after_nightfall_is_free():
    _, end = shabbat_window(date(2026, 9, 4))
    assert not is_shabbat(end + timedelta(minutes=5))


def test_a_block_straddling_the_start_of_shabbat_counts_as_overlapping():
    """A study block that begins before candle lighting and runs past it is
    still a block over Shabbat."""
    start, _ = shabbat_window(date(2026, 9, 4))
    assert overlaps_shabbat(start - timedelta(hours=1), start + timedelta(minutes=30))


def test_a_block_wholly_before_shabbat_does_not_overlap():
    start, _ = shabbat_window(date(2026, 9, 4))
    assert not overlaps_shabbat(start - timedelta(hours=3), start - timedelta(hours=1))


def test_a_winter_saturday_evening_is_free_but_a_september_one_is_not():
    """The whole reason for real sunset math: in December Shabbat is long over
    by 20:00, in September it is not."""
    assert not is_shabbat(datetime(2026, 12, 19, 20, 0))
    assert is_shabbat(datetime(2026, 9, 5, 20, 0))


def test_the_window_errs_long_never_short():
    """Five minutes too cautious costs nothing; three minutes short schedules
    study into Shabbat."""
    from studybuddy.shabbat import (
        CANDLE_LIGHTING_BEFORE, NIGHTFALL_AFTER, SAFETY,
    )
    friday = date(2026, 9, 4)
    start, end = shabbat_window(friday)
    assert start <= sunset(friday) - CANDLE_LIGHTING_BEFORE
    assert end >= sunset(friday + timedelta(days=1)) + NIGHTFALL_AFTER
    assert SAFETY > timedelta(0)
