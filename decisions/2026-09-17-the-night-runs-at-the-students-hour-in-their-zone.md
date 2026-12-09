---
title: The night runs at the student's hour, in their zone
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17: "change from run at 2am New York time to 2am the user's
location's time, and the prompt should state that. In Settings they should
set when the run occurs and how often, and have Run now. Default 2am, user
time and location."

**What was wrong.** Coast's staging run fired at 01:00 America/New_York for
every student, queued as one batch, and the agent paste said "02:00 New
York time". A student on another coast or abroad got a stale morning, and
nobody could choose the hour or the nights.

**The decision.** The night is the student's. `preferences` holds a zone
(`run_tz`, NULL meaning the university's), an hour (`run_hour`, default 2)
and the weekdays (`run_days`, seven 0/1 flags, Monday first, default all).
Settings offers a short list of zones, the hour, seven checkboxes, and the
existing "Refresh from Canvas" button. The worker asks every turn, not once
a night: `enqueue_nights(now)` queues a student's night the minute their
own clock has passed their hour on a chosen day, once per student and local
date, which is also the rule for a changed hour: the change applies to the
next date that has no job yet. "Refresh from Canvas" keys its once-a-day
row on the student's local date too.

Two runs stay distinct. Coast stages at the student's hour; the agent
drafts an hour later on its own schedule, which Coast cannot set. So the
Muse paste and the Claude routine step say the hour after Coast's, in the
student's zone, as "03:00 New York time (America/New_York)": the city for
the reader, the IANA name so an agent cannot mistake the zone. A student
who moves their hour re-pastes to move the agent's; Settings says so.

**Boundaries.** The zone is asked for in Settings and defaults to the
university's; Coast does not read the browser's clock. A zone Postgres does
not know falls back to New York inside the enqueue rather than failing it
for everyone (`safe_zone`). Deadlines and the campus date are untouched:
`campus.py` still says a deadline is the campus's fact; only the run hour
became the student's. The campus bookkeeping date still gates the expiry
pass and the heartbeat. `AGENT_QUIET` stays thirty-six hours: it measures
silence over staged work, not the clock.

**What it costs.** One join over linked students every worker turn, once a
minute when idle. A student can untick every night and Coast tells them it
will not run. The dead alarm-clock helpers in the scheduler went with the
change, so no constant can claim a run hour that is not true.

**Amends** the "queued for the campus date from 01:00" line of decision
2026-09-13 (the night is a job table).
