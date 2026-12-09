---
title: "PHY-1021: first live course, and three things it broke"
date: 2026-08-28
status: accepted
owner: Ari
---


A new Fall 2026 enrollment (PHY-1021, The Physical Universe) arrived with a
complete syllabus. The term filter picked it up with no change — term 511, as
designed. It then exposed three defects.

**1. Files can be denied with 403, not just 401.** `/courses/80290/files`
returns 403 `{"status":"unauthorized"}`. `api-findings.md` §2 claimed denials are
"401, not 403"; both occur, on the same endpoint, in the same account. Amended
there. The client survived only because throttling is detected by body text
rather than status — a bare 403 falls through to `CanvasPermissionError` and is
correctly not retried.

**2. The modules fallback was documented but never built.** The syllabus PDF is
a `File` item inside a module and reachable via `/api/v1/files/:content_id` even
though the Files tab is denied. `fetch_syllabus_text()` now falls back to modules
whenever Files yields no usable candidate — not only when it errors, since a
course can also simply have no syllabus in Files and one in a module.

**3. A weekly recurrence would have invented 7 classes that do not exist.** The
syllabus lists all 28 class dates; a `FREQ=WEEKLY;BYDAY=MO,WE` rule across
08/31–12/23 also generates 09/07, 09/14, 09/21, 09/23, 09/28, 09/30 and 10/05 —
the holiday break the schedule deliberately skips.

**Decision: explicit dates beat a recurrence.** `MeetingTime.dates` emits one
event per stated date and no RRULE. Recurrence remains for syllabi that give days
without dates. This is the same principle as refusing to guess clock times: the
calendar must not assert a class that isn't happening.

**Flagged, not corrected:** the syllabus lists `09/22, W`, but 2026-09-22 is a
**Tuesday**. Either a typo or a genuine one-off. Kept as written and reported by
`review_flags()` — silently shifting it to 09/23 would be inventing a fact.

**First FULL AI policy in the corpus.** "AI Use Policy (All Allowed) ... may be
used ... without restriction. Any content produced using Generative AI must be
cited appropriately." Every other course is CHECK, ASSIST, or UNKNOWN. FULL here
is **conditional** — generated content must carry an attribution line, so
decision #4's FULL mode needs a citation obligation attached, not just permission.

**Also notable:** grading is 50% presentations / 50% discussion participation
with **no exams at all**, and the syllabus calls that breakdown "tentative".
