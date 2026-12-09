---
title: Claude's night is a cloud routine, not a desktop scheduled task
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17, after a day spent finding out why two trial students'
dashboards had deadlines and a calendar and almost nothing written.

**What happened.** Every nightly server run for both students was `ok`.
Neither student's agent had ever run on a schedule. One had authorised
the Claude connector on 2026-09-16 and made no call at all; the other's
only two runs were at 14:30 New York on 2026-09-15, by hand, during setup.
Ari's own account, by contrast, shows an agent run near 02:00 every night
since 2026-09-13. The setup page told a Claude user to "create a scheduled
task at 02:00 daily" in the Claude app. That schedule belongs to the
desktop app and runs only while the app is open on a computer: a closed
laptop at 02:00 does not fire it, and a phone never does. Ari's Mac stays
open; a student's does not.

**The decision.** For a student whose agent is Claude, the night is a
**routine** at claude.ai/code/routines: a scheduled session in Anthropic's
cloud, which needs no device of the student's to be on. The setup page
says so, with the routines page's own labels: New routine, Instructions,
the Schedule trigger at 02:00, and Create. The text pasted is the same
`TASK_TEMPLATE`; nothing about what the agent does changes.

**The connector list is part of the instruction.** A new routine attaches
every connector the student has, and the page there says a routine "can
use these connectors, including write actions, without asking during
runs". The setup page tells the student to remove every connector except
coast, keeping Gmail on the school account only if they want the mail
report. An unattended agent holds what the night needs and no more.

**What was checked, and what was not.** On Ari's account, 2026-09-17, a
routine with no repository and only the Coast connector started in the
cloud, called `whoami` and `list_work`, got real answers, and was asked
for no approval; seven seconds, no laptop involved. His queue was empty,
so a full night of `get_item` and `submit_*` through a routine is not yet
proven; it uses the same connector and is expected to work. Not checked:
whether a student opening Claude Code on the web for the first time is
made to connect GitHub before a routine can be created. A routine needs
no repository, but the first-run screen may ask. Watch one student do it.

**What does not change.** Muse stays the default agent and schedules its
own night (decision 2026-09-12); it is free and already cloud-scheduled,
and is the first thing to offer a student whose Claude night is not
firing. ChatGPT's steps are untouched. Claude still needs a paid plan for
a custom connector.

**What this supersedes.** The "create a scheduled task at 02:00 daily"
wording of the setup page's agent step (2026-09-13 to 2026-09-17), and
the "02:00 scheduled task" of the hosted decision of 2026-09-07 where the
client is Claude. The morning alert's agent lines (2026-09-17) are how a
night that is not firing now reaches Ari without anyone checking a phone.
