---
title: Coast keeps a log of its agents' calls
date: 2026-09-17
status: accepted
owner: Ari
---

# Coast keeps a log of its agents' calls

**Decision (Ari, 2026-09-17).** The writing stays on the student's own plan.
What Coast adds is sight of it: one row per `tools/call` the student's agent
makes, holding the tool, whether Coast took it, Coast's own refusal text,
the item when the call named one, and the client. Never an argument, never
the work, never a result. A tool name Coast does not know is kept as
`unknown`, and a refusal keeps the field it names and never a key the agent
made up, because both are the agent's own words and tool names go to the
alert. About 500 rows a student a day (the cap is per server process);
deleted after 30 days by the 07:00 check, for every student; private to the
student, in their export, deleted with their account.

**Why.** The same day's question was whether Coast should write the work
itself because it cannot help with what breaks on a student's plan. Silence
was already covered (the agent's last call, the 36-hour notice, the 07:00
line). What nobody could see was an agent that ran and failed:

1. a submit Coast's validator refused, after which the agent gave up. The
   paid side-by-side of 2026-09-17 had 3 of 8 first tries refused on content;
2. items claimed and never written: a plan limit, a context overflow, a crash;
3. work written with no `report_run`, which read as three silent nights.

All three looked like a good night or like silence. A refusal went back to
the agent and nowhere else.

**What each reader gets.**

- The student, on Today, only what they can act on: "Your agent connected
  Tue at 02:04 and wrote nothing: N items still waiting. Ask it to run your
  Coast task now." Shown when the agent has asked for work (not a `whoami`
  from setup, not a run still under half an hour old) since work was
  waiting, and written nothing in 36 hours, in the silent banner's slot and never beside
  it. A refusal is Coast's bug or the agent's, not theirs, so it is not shown.
  Work written without `report_run` now counts as a run.
- Ari, in the 07:00 message: counts and tool names per opaque student id
  (refused and not resubmitted since, called and wrote nothing of what was
  waiting when it called, wrote and never closed). No refusal text: the webhook is a third party, the rule `pulse`
  follows.
- Ari, on the server: `python -m coast_server.calls [days]`, the refusals
  grouped by tool and message, commonest first. This is the list of edge
  cases to fix.

**What this does not decide.** Whether Coast ever writes an item itself when
a student's agent has failed (the fallback), and the in-app agent of
`docs/chat-agent-spec.md`. Both need the second inference exception, which
is still open. The cost figures for the first are in
`00-inbox/2026-09-17-cost-test-coast-writes-the-work.md`.

**Privacy copy.** Unchanged (Ari, 2026-09-17): the log holds no content and
nothing leaves the server. `docs/hosted-behavior.md` §6 says what is kept.

Plan and checks: `tasks/agent-call-log-plan.md`. Migration `0040`.
