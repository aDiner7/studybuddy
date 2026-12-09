---
title: The student's agent is the front door; Coast is what it knows, and every student gets one
date: 2026-09-16
status: accepted
owner: Ari
---

Ari, 2026-09-16, approving `docs/muse-as-the-front-door.md`, the answer
to trial item C6 ("Muse more fundamental to the product").

**The decision.** Coast is the system of record for a student's term;
the student's agent is the interface to it. Today the dashboard is the
interface and the agent is a night worker. From here the agent is the
thing the student talks to: it briefs them in the morning, nudges on
what needs them, quizzes them from the notes Coast wrote, plans around
their real week, and does the errands around school under Muse's own
approval gate. The dashboard becomes where the student reviews and
approves. Every student on a free Muse account gets this, and every
piece is a plain connector tool, so a student on Claude or ChatGPT
gets the same product.

**What Coast builds, in this order, each gated on the one before.**

1. The client name from `initialize` recorded on every run and
   submission and shown on Today ("Muse ran at 02:04"), and a
   sixty-second grace on the old access token after a refresh. Gate:
   the trial's cron row turns green from Coast's own record.
2. The standing instructions move into `initialize`; the pasted prompt
   shrinks to the URL, the OAuth hint and the cron times. Gate: a fresh
   Muse account with the short paste drafts a queue and closes with
   `report_run`.
3. `get_attention`, one read tool returning what needs the student (a
   deadline within three days with no draft, a failed run, an expiring
   token, a missing syllabus, a registration window, an item waiting
   for review, an unpaid account after the first run), and a second
   standard cron, the morning brief at 07:30. Gate: a week of briefs on
   Ari's account read against the dashboard.
4. A single-file `coast` CLI served from the server, so every student's
   Muse builds the same tested connector, only if a second student's
   client breaks.
5. `submit_busy`: the agent reports free and busy windows for fourteen
   days before the night plans; study blocks route around them. Coast
   holds no scope on the personal calendar and never sees titles. Gate:
   one week where the plan was not rebuilt by hand.
6. `get_review` and `submit_review_result`: chapter questions out, results
   back, mastery on the Review tab, the mock exam leaning on the weak
   chapters. Last, and only after minutes reviewed a week are measured
   against the Review tab today: if students review more in total, the
   hours do not fall and this comes out.

Onboarding (2026-09-16) offers the agent as the morning brief, not the
drafting; the drafting cron rides along in the same paste. A Claude
student's task text says to add the Gmail connector and write the mail
report if it holds the inbox (trial item C1).

**What this supersedes.** Step 4 of the Muse decision of 2026-09-12 (an
attention tool gated on the trial showing Muse proactive enough): the
trial showed it on day one, so the tool is step 3 above. Nothing else.

**What does not change.** The objective function, and the standing
rule to the agent that an errand the student would not otherwise do is
a regression. The agent never receives the Canvas token and never
submits to Canvas. Coast never sends, never pays, never registers, and
never holds a mail, payment or portal credential. Coast never calls
Muse; there is no API, and the handshake runs from the agent to Coast.
Course selection stays out. No Muse-only surface is built: Muse is
eight days old with no developer documentation, and a Meta roadmap
change must cost a prompt, not a rewrite.

**Recorded, not decided.** Letting Muse mint the Canvas token in its own
browser would cut onboarding's one hard step to zero and would put the
token through the agent's context, reversing the rule that the agent
never holds it. That needs its own decision if it is ever wanted.

**Measure.** Students on a free Muse account who, in their first two
weeks, receive a morning brief on five or more days and report at
least one action taken from it, against the hours they report saved.
If briefs are read and hours do not move, the brief is a notification,
not a feature, and it comes out.

**Step 2 shipped 2026-09-17, at Ari's word, ahead of its gate.** The whole
routine now lives in `INSTRUCTIONS` in `mcp.py`, served at `initialize`
on every connect; the Muse paste is the address, the OAuth hint, the run
time and the one hard rule ("never submit to Canvas"), under seventy
words, and the Claude/ChatGPT task text is two lines. The gate, a fresh
Muse account drafting a queue and closing with `report_run` from the
short paste, is still to be run; until it is, an agent that reads the
served instructions loosely has nothing in its own task to fall back on.
Ari's and student U's Muse tasks keep their long 13 Sep text and are covered
by the served instructions either way.
