---
title: "Schedule swaps are modelled, and the calendar is audited daily"
date: 2026-08-28
status: accepted
owner: Ari
---


**Swaps are now a first-class rule, not an ad-hoc exclusion.**
`coast/schedule.py` holds `session_dates()`, and
`data/yu-no-class-days.json` gains `schedule_swaps`:

    2026-09-16: MO    (Wednesday running a Monday timetable)
    2026-09-22: FR    (Tuesday running a Friday timetable)
    2026-10-07: MO

**The rule:** on a swap day a course meets if the **swapped** weekday is in its
meeting days, not the actual weekday. **A no-class day always beats a swap**, so
a swap can never resurrect a class on a yom tov — pinned by a test.

Previously 9/22 was patched into `all_schools` as though it were a holiday. It is
not: it is a normal school day running a different timetable, and modelling it as
a day off happened to give the right answer only because none of Ari's courses
meet on Friday. A Friday course would have been wrongly deleted. Session counts
are unchanged after the rewrite, which is the point — the same result now comes
from the correct rule rather than a coincidence. 8 tests cover it, including the
case where a Monday-only course *gains* a session on a swapped Wednesday.

**2026-12-08 is deliberately not a swap.** The calendar says "Friday Classes
Meet" *and* "UTS Classes Meet" *and* "Non UTS Classes meet after 3pm" — an
exception day, not a clean substitution. All courses are kept; POL-1301 at 15:00
sits exactly on the "after 3pm" boundary and is flagged in the data file.

**`scripts/audit_calendar.py` now runs in the daily job.** It compares expected
sessions against the live calendar and reports MISSING / EXTRA / DUPLICATE per
uid, exiting non-zero on any drift. Both silent failures this project has already
had — the uid-shape change that doubled every Zman class, and the swap day that
scheduled six phantom classes — were invisible until something swept for them.
Now something does, every morning. Current state: 267 expected, 267 live, 0/0/0.
