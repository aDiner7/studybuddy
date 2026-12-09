---
title: "RETRACTION: syllabi sometimes do carry meeting times"
date: 2026-08-27
status: accepted
owner: Ari
---


**Retracts my own statement earlier this session** that YU syllabi don't carry
meeting times, and softens `docs/api-findings.md` §6's conclusion.

`MAT-1160`'s syllabus states `Days/Time: Tuesdays/3:00 PM- 4:15 PM;
Thursdays/3:00 PM- 4:15 PM`, `Room: Furst Hall, Room F215`, and
`Duration: August 26th, 2025 - January 1st, 2026` — days, clock times, room, and
semester bounds. That is the complete calendar-fill input, from the source
api-findings said to give up on.

**What stands:** meeting times are genuinely absent from the Canvas *API*.
**What was wrong:** the conclusion "enter the class blocks by hand once."

**Decision:** the calendar fill reads the syllabus first and asks only for what
the syllabus doesn't supply. It is 1 of 6 syllabi, so hand entry stays the
fallback — but asking first, when the answer is sitting in a PDF already
downloaded, is the wrong default.

**Consequence:** `SyllabusExtract` needs a meeting-times field. Not added yet —
flagged here so the calendar work starts from the right model.
