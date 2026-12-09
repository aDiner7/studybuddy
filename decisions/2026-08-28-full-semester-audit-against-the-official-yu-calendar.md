---
title: "Full-semester audit against the official YU calendar"
date: 2026-08-28
status: accepted
owner: Ari
---


Swept every canvas-agent event from 2026-08-25 to 2027-01-10 and compared each
official calendar entry against what is on the calendar.

**Duplicates: zero.** 267 events, no repeated (summary, start), no repeated uid.
Per-course counts match the extracts exactly.

**Holidays: all clear.** Labor Day, Fast of Gedaliah, Yom Kippur, all four Sukkot
weekdays, Travel Day and Thanksgiving each hold 0 blocks. The UTS Chanukah break
correctly keeps Yeshiva College blocks while the Zman courses are off.

**Three real errors the audit caught:**

1. **2026-09-22 ran a full day of classes that do not happen.** The official
   calendar marks that Tuesday "**Friday classes meet**". None of Ari's courses
   meet on a Friday, so *no class of his runs that day* — yet six were scheduled.
   A schedule swap is not a holiday, and nothing in the pipeline modelled one.
2. **PHY-1021's "09/22, W" was a typo, now proven.** Flagged as suspicious when
   the dates were first extracted (9/22 is a Tuesday). The official calendar
   settles it: Tue 9/22 runs a Friday timetable and Wed **9/23** is Remote
   Instruction. The date was moved to 09-23, where PHY now correctly appears.
3. **The UTS Chanukah break wrongly swallowed 2026-12-08.** The calendar says
   "**UTS Classes Meet**" that day (with non-UTS meeting after 3pm). Three Zman
   sessions had been deleted that actually happen. Removed from `uts_only`.

**One false alarm, worth recording:** the audit flagged 12/21 as "UTS finals, no
class" while PHY-1021 and POL-1101 sat on the calendar. That is correct — the
general term runs to 12/23 and only UTS is in finals. The *check* was wrong, not
the calendar.

**Verified after the fix:** 09-22 empty, PHY back on 09-23, UTS present on 12-08,
0 duplicates, 267 events.

**Lesson: holidays were the easy half.** Schedule *swaps* — "Monday classes meet"
on a Wednesday, "Friday classes meet" on a Tuesday — are invisible to a
day-off model and silently produce a full day of wrong blocks. 9/16 and 10/07
happen to be correct only because every affected course meets Mondays anyway.
