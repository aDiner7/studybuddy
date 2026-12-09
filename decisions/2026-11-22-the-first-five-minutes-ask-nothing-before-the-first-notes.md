---
title: The first five minutes ask nothing before the first notes
date: 2026-11-22
status: accepted
owner: Ari
---

# The first five minutes ask nothing before the first notes

Ari, 2026-11-22, on the setup questions: "we need to think about the first 5 minutes and delivering the aha
moment with as little friction as possible." He approved the flow below the same day ("Yes, build it"). Builds on
`2026-11-22-coast-runs-in-muse-chatgpt-and-claude-with-no-dashboard`.

## The aha moment

Finished notes and a quiz for a lecture the student had this week, in their own chat. The week ("here is what is
due") comes seconds before them, as the opening line while the notes are written.

## Decided

1. **Two steps on the site, then the chat.** Sign in, connect Canvas (Coast never takes the token in a chat; the
   first Canvas read starts at the paste), then pick a chat and add Coast. Nothing else is asked on the site.
2. **Pick one of three, none picked for them.** The step after Canvas is a menu of Muse, ChatGPT (Plus or Pro) and
   Claude (Pro, Max or Team), each with the plan it needs. The pick is saved as `preferences.agent`, Muse
   included (migration 0187 admits `muse` again); it names the site's steps and pages, while the calling
   client decides the connector's instructions, all three by how the client proved itself. An account from
   before the pick was saved is named by its live grants: Muse alone, else ChatGPT, else Claude.
3. **No questions page on the agent path.** Setup is Canvas, then the chat; it is done at the chat's first call
   while a connection is live (a student who disconnected sees the steps again), with no goal gate. The site then says "You're set, talk to <chat>" and keeps the message that starts it.
   Study time, goal and agent name stay at their defaults, in Settings.
4. **The chat says the week, then works, then asks.** whoami's `setup.next`: ask nothing; tell the week from
   get_today; start the first run (three items); under the first notes, one line offering to leave out a class
   they never study; only after report_run, Gmail, Google Calendar and Google Drive, and overnight runs.
5. **The agent guide follows.** `/setup.md` describes the three chats and this order; its test walks the
   wizard's steps.

## Open

- Free ChatGPT and Claude plans cannot add Coast: Muse is the free path. Whether the menu should lead with Muse
  for a student who has neither paid plan is not decided.
- `/llms.txt` still names the guide "for Claude or ChatGPT"; the site-copy branch owns that line.
