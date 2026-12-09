---
title: "Chagim excluded from the Zman courses, from the registrar's PDF"
date: 2026-08-28
status: accepted
owner: Ari
---


**Source:** `UG Academic Calendar 2026-27 v15_1.pdf` from
`yu.edu/registrar/ug-calendar`, parsed with pypdf using **text positions** — the
calendar is a grid, so plain extraction loses which day each entry belongs to.
Entries were mapped to weekday columns by x-coordinate against the Sunday–Friday
headers.

**Mon–Thu days on which UTS/JSS classes do not meet:**

| date | day | reason |
|---|---|---|
| 2026-09-14 | Mon | Fast of Gedaliah |
| 2026-09-21 | Mon | Yom Kippur |
| 2026-09-28 … 10-01 | Mon–Thu | Sukkot |
| 2026-10-05 | Mon | Travel Day (after Simchas Torah) |
| 2026-11-26 | Thu | Thanksgiving |
| 2026-12-07 … 12-10 | Mon–Thu | UTS Chanukah Break |

Regular classes end **2026-12-17**; UTS finals run 12/21–12/23, so no class
blocks are emitted after 12/17 even though the registrar's term runs to 01/05.

**Decision: explicit dates, not RRULE + EXDATE.** Each Zman meeting block now
carries its full computed date list — the weekly pattern minus the exclusions —
reusing the same path that keeps PHY-1021 accurate. A block can then never land
on a yom tov by construction, and the exclusion set is visible in the extract
rather than encoded in a recurrence string.

**Verified:** 0 blocks on Yom Kippur, Sukkot, Thanksgiving or Chanukah; the week
of 09-27 → 10-03 is empty. 156 sessions inserted.

**Deliberately kept as class days:** the mid-September stretch the calendar marks
**REMOTE INSTRUCTION** (9/15–9/18, 9/22–9/24). Those classes *do* meet — remotely
— so removing them would delete real sessions. Days marked "Monday classes meet"
or "Friday classes meet" are also kept: the day runs, on a different timetable.

**Two things not resolved, and left as class days rather than guessed away:**

1. **Labor Day, 2026-09-07.** The calendar marks it "Labor Day / MYP Classes",
   which says MYP meets but is silent on JSS. Yeshiva College had no class that
   day (PHY-1021's syllabus skips it). Kept as a class day for the Zman courses;
   if JSS was off, one block is wrong rather than a whole week missing.
2. **Whether "UTS Chanukah Break" spans the whole 12/6–12/11 week** or only part.
   Read as the full Mon–Thu block.

Both are one-line fixes in `NO_CLASS` if Ari confirms otherwise.
