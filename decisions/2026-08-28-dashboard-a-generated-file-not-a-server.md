---
title: "Dashboard: a generated file, not a server"
date: 2026-08-28
status: accepted
owner: Ari
---


**Decision:** `scripts/build_dashboard.py` writes a single self-contained
`data/cache/dashboard.html`, rebuilt as stage 5 of the daily job.

**Why not a web app.** A server means a process to keep running, a port, an auth
surface in front of personal schedule data, and a second source of truth that
can disagree with the extracts. A generated file has none of that: **0 external
requests**, 3.7 KB, works offline, and cannot drift because it is rebuilt from
the data on every run. For a single-user tool that is strictly better.

**Empty sections say why they are empty.** "Nothing posted. Canvas holds no
assignments for any current course yet — the daily watch will notice the first
one." An empty box looks like a bug; a stated reason is information. Same for
notes and quizzes, which report how many slide files are staged and the exact
command to stage more.

**The distinction the data model is built around:** a class block is a timed
event, a deadline is an all-day banner. Mixing them produces a schedule claiming
you are in class all day on the day an essay is due. `day_schedule()` and
`upcoming_deadlines()` filter on `all_day`, and tests pin both directions.

**A day with no classes still appears in the week view.** A free Friday is
information; dropping it silently reshapes the week.

**Canvas failure is contained:** if the API is unreachable the schedule still
renders from local extracts and the deadlines panel names the error, rather than
the whole page failing.

**First build, honestly:** next up JTH-1022 Monday 09:00 Furst F301; no classes
today (term starts Monday); no assignments; no notes; 7 courses, 267 sessions,
shadow 0/3, 6 extracts needing review.

**Theme-aware and mobile-legible** via `prefers-color-scheme` and a responsive
grid, since it will mostly be opened on a phone or in a browser tab left open.
