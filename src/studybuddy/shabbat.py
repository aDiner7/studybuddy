"""Shabbat and sunset, for a study planner that must not schedule over it.

A fixed clock time will not do. Sunset in New York moves from about 19:45 in
early September to about 16:30 in late December, so "Friday evening" is a
different hour in October than in December -- and getting it wrong means either
scheduling study during Shabbat or needlessly blocking a free winter evening.

This is the standard NOAA sunrise/sunset algorithm. No dependencies: adding a
package for forty lines of arithmetic that never changes is not worth it.

The margins are the halachic ones and are deliberately conservative:
  - candle lighting is 18 minutes BEFORE sunset on Friday
  - Shabbat ends at nightfall, taken here as 50 minutes after sunset on
    Saturday (a common stringency; err late rather than early)
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone

# Wilf campus, Washington Heights. The planner is for one student at one
# college; a configurable location would be complexity with no user.
LATITUDE = 40.8506
LONGITUDE = -73.9290

CANDLE_LIGHTING_BEFORE = timedelta(minutes=18)
NIGHTFALL_AFTER = timedelta(minutes=50)

# The algorithm ignores elevation and local refraction and lands within about
# three minutes of published tables. Widen the window by five minutes at each
# end so that error can only ever make the window LONGER. Being five minutes
# too cautious costs nothing; being three minutes short schedules study into
# Shabbat.
SAFETY = timedelta(minutes=5)


def _eastern_offset(day: date) -> timedelta:
    """US Eastern UTC offset. DST runs 2nd Sunday of March to 1st Sunday of
    November, which is a rule rather than a table, so it does not go stale."""
    def nth_sunday(year: int, month: int, nth: int) -> date:
        first = date(year, month, 1)
        first_sunday = first + timedelta(days=(6 - first.weekday()) % 7)
        return first_sunday + timedelta(weeks=nth - 1)

    start = nth_sunday(day.year, 3, 2)
    end = nth_sunday(day.year, 11, 1)
    return timedelta(hours=-4) if start <= day < end else timedelta(hours=-5)


def sunset(day: date, latitude: float = LATITUDE,
           longitude: float = LONGITUDE) -> datetime:
    """Local sunset, naive local time. NOAA algorithm."""
    # Days since 2000-01-01. No half-day term: the +0.5 an earlier version
    # carried put every sunset exactly 12 hours early. Checked against
    # published New York sunsets across the year -- see test_shabbat.py.
    n = day.toordinal() - date(2000, 1, 1).toordinal() - longitude / 360
    mean_anomaly = (357.5291 + 0.98560028 * n) % 360
    centre = (1.9148 * math.sin(math.radians(mean_anomaly))
              + 0.0200 * math.sin(math.radians(2 * mean_anomaly))
              + 0.0003 * math.sin(math.radians(3 * mean_anomaly)))
    ecliptic = (mean_anomaly + centre + 180 + 102.9372) % 360
    transit = (2451545.0 + n + 0.0053 * math.sin(math.radians(mean_anomaly))
               - 0.0069 * math.sin(math.radians(2 * ecliptic)))
    declination = math.degrees(math.asin(
        math.sin(math.radians(ecliptic)) * math.sin(math.radians(23.4397))))

    # -0.833 degrees: the sun's apparent radius plus atmospheric refraction.
    cos_hour = ((math.sin(math.radians(-0.833))
                 - math.sin(math.radians(latitude)) * math.sin(math.radians(declination)))
                / (math.cos(math.radians(latitude)) * math.cos(math.radians(declination))))
    cos_hour = max(-1.0, min(1.0, cos_hour))       # polar day/night guard
    hour_angle = math.degrees(math.acos(cos_hour))

    julian_set = transit + hour_angle / 360
    as_utc = datetime(2000, 1, 1, 12, tzinfo=timezone.utc) + timedelta(
        days=julian_set - 2451545.0)
    return (as_utc + _eastern_offset(day)).replace(tzinfo=None)


def shabbat_window(any_day_in_week: date) -> tuple[datetime, datetime]:
    """(start, end) of the Shabbat containing or following `any_day_in_week`.

    Start is Friday candle lighting; end is Saturday nightfall.
    """
    friday = any_day_in_week + timedelta(days=(4 - any_day_in_week.weekday()) % 7)
    saturday = friday + timedelta(days=1)
    return (sunset(friday) - CANDLE_LIGHTING_BEFORE - SAFETY,
            sunset(saturday) + NIGHTFALL_AFTER + SAFETY)


def is_shabbat(moment: datetime) -> bool:
    """Whether a moment falls within Shabbat."""
    # Check the Shabbat of this week AND the previous one: a Saturday morning
    # belongs to the Shabbat that began the day before.
    for offset in (0, -7):
        start, end = shabbat_window(moment.date() + timedelta(days=offset))
        if start <= moment <= end:
            return True
    return False


def overlaps_shabbat(start: datetime, end: datetime) -> bool:
    """Whether any part of a block falls in Shabbat."""
    for offset in (0, -7):
        s_start, s_end = shabbat_window(start.date() + timedelta(days=offset))
        if start < s_end and end > s_start:
            return True
    return False
