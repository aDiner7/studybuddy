"""Turning a weekly meeting pattern into the actual list of class dates.

Two things make this more than a weekday filter, and both were learned the hard
way against the real YU calendar:

1. **No-class days** -- chagim, Thanksgiving, Labor Day.
2. **Schedule swaps** -- YU runs "Monday classes meet" on some Wednesdays and
   "Friday classes meet" on some Tuesdays. A day-off model cannot see these. On
   2026-09-22 that put a full day of six classes on the calendar that do not
   happen, because none of Ari's courses meet on a Friday.

A swap replaces the day's timetable: a course meets if the SWAPPED weekday is in
its meeting days, not the actual weekday. A no-class day always wins over a swap,
so a swap can never resurrect a class on a yom tov.
"""
from __future__ import annotations

from datetime import date, timedelta

WEEKDAY = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def session_dates(
    days: list[str],
    start: date,
    end: date,
    skip: set[str],
    swaps: dict[str, str] | None = None,
) -> list[str]:
    """ISO dates a course with this weekly pattern actually meets."""
    swaps = swaps or {}
    wanted = {WEEKDAY[d] for d in days}
    out: list[str] = []
    cur = start
    while cur <= end:
        iso = cur.isoformat()
        if iso in skip:                      # a holiday beats everything
            cur += timedelta(days=1)
            continue
        effective = WEEKDAY[swaps[iso]] if iso in swaps else cur.weekday()
        if effective in wanted:
            out.append(iso)
        cur += timedelta(days=1)
    return out
