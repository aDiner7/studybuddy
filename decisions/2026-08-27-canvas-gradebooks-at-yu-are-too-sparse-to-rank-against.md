---
title: "Canvas gradebooks at YU are too sparse to rank against"
date: 2026-08-27
status: accepted
owner: Ari
---


**Finding, from the live account:** 5 of 7 completed courses contain exactly one
gradebook row — `Roll Call Attendance`. Calculus I's entire Canvas grade is one
attendance percentage. Only COM-1320 (Data Structures, 14 assignments) and
COM-1310 (18) have real gradebooks.

**Why this matters more than any simulator bug:** the leverage engine can only
rank work it can see. If professors do not post assignments to Canvas, there is
nothing to rank, and the engine's output for those courses is not wrong — it is
empty. The project's central feature is bounded by other people's data hygiene.

**Decision:** none yet. This is flagged before more is built on the assumption
that Canvas knows what work exists. Options, unranked: restrict the engine to
courses above a gradebook-density threshold and say so; drive deadlines from
syllabus extraction rather than the Canvas gradebook; or accept that the engine
serves the CS courses and the calendar/notes features serve the rest.

**Note on `hide_final_grades`:** COM-1320's total is suppressed by the API, but
it is trivially reconstructible from the visible per-assignment scores — 84.90%.
The tool must suppress it locally by choice. Surfacing a total an instructor
deliberately hid is a trust problem, not a feature.
