---
title: "Setup happens inside Claude, and Claude keeps the calendar, for students on the agent path"
date: 2026-10-02
status: accepted
owner: Ari
---

# Setup happens inside Claude, and Claude keeps the calendar, for students on the agent path

Ari, 2026-10-02: after signing up with Google, the student adds Coast to Claude and the rest of
setup happens inside Claude. Plan: `00-inbox/2026-10-02-onboarding-in-claude-plan.md`.

## Decision

- **Admin-switched students only** (the agent-path switch). For them the site's setup is
  Claude, Canvas, the questions: step 1 is "Add Coast to Claude" in place of the Canvas
  paste. Everyone else's setup is unchanged.
- **Connect first, publish second.** On "set me up" Claude first checks its own connectors for Gmail and
  Google Calendar, asks the student to connect any missing one (a link to Claude's connector
  settings; it never connects anything itself) and waits until they say it is done. Only then
  does it publish the page, since a page's capabilities are fixed when it is published.
- **Inside Claude,** "set me up" makes Claude publish the Coast page, which opens on Coast's own
  wizard drawn through the doors (`/onboarding` in `inclaude.PAGES`): Canvas, then the questions,
  then Today. Inside Claude the step count drops the Claude step, since Claude is already added.
- **The Canvas paste goes through the page,** never the chat, and only while no Canvas is
  linked (`tools._form`). Changing the token stays on the site.
- **Claude keeps the calendar** through the student's Google Calendar connector:
  - **What:** Coast's next 14 days (`get_calendar`, which now names each event's `uid`), one
    event each, marked `coast:<uid>` in its description. Missing events are added, changed ones
    updated, and marked events Coast no longer lists are removed. An unmarked event is never touched.
  - **When:** the page syncs once each time it is opened and after Do my work; the nightly
    agent is told to do the same.
  - **The old way, off for these students:** Coast's own calendar writing (`google_mirror`) skips
    them, and the feed is offered nowhere to them. Settings says Claude keeps the calendar.
- For these students the agent is shown as Claude.

## Checked

- **Tests:** 941 server tests pass.
- **Calendar mock:** the first sync updated 1, added 3 (one all-day), removed 1 and left two
  personal events alone; a second sync only read.
- **Sandbox:** the site's Claude step; inside Claude, Canvas then Meet Finn then Today.

## Open

A student whose calendar Coast's server already wrote, as Ari's has, would see both sets
of events once switched; those older events carry no mark. A one-off cleanup is owed before
switching such a student.
