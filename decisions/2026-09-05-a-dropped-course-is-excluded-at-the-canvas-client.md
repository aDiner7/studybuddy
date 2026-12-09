---
title: "A dropped course is excluded at the Canvas client, and a dated term is what makes a class current"
date: 2026-09-05
status: accepted
owner: Ari
---

**What happened.** The registrar import archived JUD-2640 at 14:22 on
2026-09-05. Canvas still served the course at the 15:00 sweep, so roster sync
reported it as NEW and asked the scheduled session to write its extract
again, and every stage that reads `active_courses()` -- the dashboard's
assignments, roll-call and chat links, the watch, the calendar's deadlines,
the study plan -- kept pulling its data. At the same time HES-1040, which
the registrar lists with no meeting times, was missing from every dashboard
tab, because the class list was "every extract that produced a calendar
block".

**Decision.**

1. The dropped set is `data/extracts/archived/` minus the live extracts
   (`roster.dropped_codes`). Both archivers -- roster sync when Canvas stops
   serving a course, the registrar import when Banner stops listing it --
   already write there, so the file move is the single fact every reader
   agrees on. A live extract wins over a stale archived copy, and a repeat
   drop filed as `<code>.<date>.json` still names its course.
2. `CanvasClient.active_courses()` applies that set once, after term
   selection, so no caller can forget to. Canvas may lag Banner by a day; for
   that day the course is served and held out. Roster sync is the one stage
   that reads the unfiltered list, and it prints a `HELD` line naming the
   course and the archived file to move back if the archive was a mistake --
   otherwise a wrong archive that Canvas keeps serving would be invisible for
   good. The held course is not counted in the roster, so when Canvas drops
   it there is nothing to count down and nothing left to archive.
3. A class is current when its extract carries a dated, unfinished term
   (`calendar_sync.in_term`), not when it produced a block. Syllabus-only
   extracts from past terms have no dates and stay out; a finished term stays
   out; a registered course with no published meeting times is in, with "no
   classes yet" where its attendance would be.
4. A drop clears the course's credits and its instructor entry together.

**Cost.** One more directory listing per `active_courses()` call. The client
now reads `data/`, which it did not before; it does so lazily to keep the
import graph acyclic.
