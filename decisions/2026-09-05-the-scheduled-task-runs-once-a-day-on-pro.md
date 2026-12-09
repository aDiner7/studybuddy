---
title: "The scheduled task runs once a day on Pro, twice on Max, and on Sonnet"
date: 2026-09-05
status: accepted
owner: Ari
---

**Decision.** The Desktop scheduled task that writes notes, quizzes, mock
exams and homework drafts runs **once a day at 02:00** for a student on the
$20 Pro plan, pinned to **Sonnet**. Two in the morning, because Pro's
five-hour window is shared with every session the student opens: a run at
02:00 has fully refilled the window by the time they sit down to work,
whereas a 07:00 run followed by a heavy homework session at 08:00 can stall
it. Ari's own copy runs at 02:00 and 20:00
because his Max plan carries it. Nobody's copy runs on Fable: Pro does not
include Fable in its usage limits at all, and a run that lands on it either
bills usage credits or fails.

**Why.** Measured from the ten real runs of `canvas-homework-draft` between
2026-08-29 and 2026-09-05, all on Opus 5:

| Run | Turns | Cache-read tokens | Output tokens |
|---|---|---|---|
| Quiet, nothing new | 4–42 | 0.2–3.5M | 2–17k |
| New material in a course or two | 87–175 | 9–29M | 30–100k |
| First-week backlog (the two 20:00 runs) | 346–399 | 100–128M | 230–305k |

Anthropic publishes no token quota for Pro, only that Pro is the 1x baseline
and Max is 5x or 20x, with a rolling five-hour window and a weekly cap shared
with chat. A normal run fits one Pro window on Sonnet; a second run the same
day, plus any chat, will hit the cap on some days and die mid-task. Once a
day, before the student is awake, is the setting that never strands a
half-written note and never blocks a session they start themselves.

**The machine has to be awake.** A Desktop task fires only while the app is
open and the Mac is not asleep; a lid closed at 02:00 skips the run, and the
app then starts one catch-up run on wake, which is the morning-collision case
the 02:00 slot exists to avoid. Setup turns on *Keep computer awake* under
Settings, Desktop app, General; a closed lid still sleeps.

**What the launchd job costs.** Nothing on Claude. `run-calendar-fill.sh`
is Python, transcription is local whisper.cpp, and the one API call (grade
weights) fires only on an enrolment change and is cached on the syllabus hash.

**How the model is pinned.** The Desktop app keeps the model in the task's
Edit form, not in `SKILL.md`, and `update_scheduled_task` has no model
field. `model: sonnet` in the SKILL.md frontmatter is the documented skill
override and is set on Ari's copy, but whether the scheduler honours it is
unverified: the Edit form is the route that is known to work.

**Consequence for onboarding.** The zip does not yet ship the task; notes are
written on demand in a session (ONBOARD.md §8). When the task ships, it
ships with this schedule and this model.
