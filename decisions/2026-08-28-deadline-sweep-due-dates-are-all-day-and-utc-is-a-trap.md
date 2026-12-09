---
title: "Deadline sweep: due dates are all-day, and UTC is a trap"
date: 2026-08-28
status: accepted
owner: Ari
---


**Decision:** `deadlines.py` turns every dated Canvas assignment into an
**all-day** calendar event on its **campus-local** due date, wired into the
calendar fill. Class blocks come from the registrar; due dates exist only in
Canvas, so this is the one thing Canvas is authoritative for.

**The bug this design exists to avoid, proven on real data.** Canvas returns
`due_at` in UTC. A deadline of 23:59 America/New_York arrives as `03:59Z` the
**next day**, so reading the date off the UTC string places it a day LATE — the
direction that costs marks. Tested against three real dated assignments in
COM-1310:

    2026-02-02T04:59:59Z  ->  2026-02-01 23:59 local   <<< a naive read is a day late
    2026-03-30T20:30:00Z  ->  2026-03-30 16:30 local
    2026-05-14T13:30:00Z  ->  2026-05-14 09:30 local

**One of three** would have been wrong. Every due date now goes through
`due_local_date()`, and DST is handled by `ZoneInfo` rather than a fixed offset.

**All-day rather than timed**, because a due date is a day and a timed block
would collide with a schedule already holding five classes a day. The local due
*time* is kept in the summary — 09:00 and 23:59 are very different deadlines.

**Two Google Calendar details that are silent failures if missed:** an all-day
event must use `date`, not `dateTime` (a timed event sent with `date` silently
becomes all-day), and the all-day **end date is exclusive** — sending the same
date renders a zero-length event that vanishes. Both are pinned by tests.

**Uid is `canvas-agent-due-<assignment_id>`**, distinct from a class block's and
stable across a moved deadline, so a rescheduled assignment *moves* rather than
duplicating. A deleted assignment becomes an orphan that `--prune` clears.

**The sweep is wrapped so it can never break the calendar fill:** if Canvas is
unreachable the class blocks still sync, with the failure reported.

**Currently it emits nothing** — Canvas holds 0 assignments across all three
current courses. This is the feature that makes the daily job worth running, and
it is idle until a professor posts something. The watch will say when.
