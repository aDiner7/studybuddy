---
title: The run is a Do my work press on the student's own plan; the nightly schedule is optional
date: 2026-09-28
status: accepted
owner: Ari
---

Ari, 2026-09-28, after watching students stall at the agent step: "i want
studnets to powert it wirh thuer own subscriptions." Plan:
`00-inbox/2026-09-28-do-my-work-button-plan.md`, approved the same day.

**The problem.** The agent step had two halves: adding the connector (three
presses) and scheduling a nightly routine (five steps Coast cannot shorten).
Setup did not finish until the routine had fired on a later night. Coast
writing the work on its own servers was ruled out on cost, and nothing can
change a student's Claude or ChatGPT settings on their behalf (2026-09-14).

**The decision.**

- The run is a **Do my work** button. It opens the student's agent with
  `RUN_NOW_PROMPT` (the routine's text, "now" for "nightly") in the box and
  nothing sent. Claude and ChatGPT get a `?q=` link. Muse gets the ask box on
  Today and a copy on the setup page. The student presses Send; the run is on
  their plan.
- The button is for the agent connected, else the preference.
- The agent step is done at the agent's first tool call of any kind
  (milestone `agent_connected`, now recorded with the call log), the same
  day. The connect handshake (`initialize`, `tools/list`) stamps the token
  too and does not count: a tick for connecting was the trap of 2026-09-17.
  The setup wizard hands over on it, and Today says "You're set" for a day
  only once every gate has passed and an agent is still connected. The
  step's tick still reopens after three quiet nights, or 36 hours with work
  waiting.
- The nightly routine, and Muse's own schedule, fold under "Want it done while
  you sleep? Schedule it once". They are offered, not required.
- Today's agent lines carry the button in place of "set up the nightly
  routine", with the schedule offered after it.

**What this supersedes.** In *The agent step is earned by a call, not by
connecting* (2026-09-17) the call no longer has to come on a later night: the
first-night gate added on 2026-09-25 (`first_night_due`) is gone. The
`agent_scheduled` milestone is still recorded and no longer gates anything.
*Claude's night is a cloud routine* (2026-09-17) stands for the students who
schedule one.

**What it costs.** One press a day, not zero, for a student with no schedule.
A student who never opens Coast writes nothing, as before. A long queue in one
chat can hit the plan's message cap. Items finished stay finished, and a
second press carries on.
