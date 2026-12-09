---
title: Setup says less, and the dashboard waits for the last page
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, after onboarding a teammate on a phone: the setup pages
say too much, a student can leave for the dashboard before setting up, the
calendar page has no way past it, and the nightly schedule is a second job
after the first run.

**The decision.**

- **Less wording on every page.** Each step keeps one line of purpose and
  the presses. The explanations of what Coast is doing are gone. What a
  student needs to finish a form stays: the Canvas expiry, ChatGPT's OAuth
  tick, the routine's 9:00 AM default and its connectors.
- **The calendar page can be skipped.** Continue is a button. Skip is a
  second one, remembered in `preferences.calendar_skipped` (migration 0066).
  `current_step` and `set_up` take the skip for the feed. Today still offers
  the two Add buttons until a feed exists. Create the feed, which shows the
  address once for a calendar that is neither Apple's nor Google's, folds
  under "Another calendar app?".
- **The dashboard waits.** Open your dashboard is on the last page only, and
  `/onboarding?go=1` does nothing before it. Home sends a student back to
  setup until the goal and calendar pages are passed or skipped. Two
  accounts are never sent back: one whose agent has called (settled before
  these pages existed), and an expired one, whose read-only dashboard is
  promised. The agent page is not gated: a student who cannot connect an
  agent is not held in the wizard, which was the trap of 2026-09-25.
- **The first run asks the agent to schedule the night.** Coast cannot
  create anything in a student's agent (2026-09-14), and a Claude routine is
  made only in the routines form, the desktop app or Claude Code. So the
  first Do my work, for Claude and ChatGPT, carries one more sentence
  (`RUN_THEN_SCHEDULE`): schedule the nightly text every day at the
  student's hour, unless one already exists, and say so if you cannot. Muse
  is left alone: its connect prompt already schedules. For a Claude student
  the routine steps sit open under the button on the first-run page, since
  Claude's chat cannot schedule. After the first call the button is the
  plain run again.
- ChatGPT's block says to use a browser, on a computer if possible: adding
  an MCP app is web-only, and the phone app has no Create.

**What this amends.** *Settings holds the connections; the wizard only sets
them up* (2026-09-19): the wizard now hands over on Canvas and the feed or
its skip. *The run is a Do my work press; the night is optional*
(2026-09-28): the night is still optional, and the first press now asks for
it. *Setup hands over to Today through a thinking line* (2026-10-01): Open
your dashboard is offered on the last page only.

**What it costs.** A student mid-setup cannot open Settings until two
pages are passed; each has a Skip. Whether ChatGPT schedules itself from
that sentence, and whether a scheduled ChatGPT task reaches Coast, is
untested. Claude will answer that it cannot schedule. The calendar and
agent clips were recorded before these changes and show the old wording.
The Muse path has no clip yet.
