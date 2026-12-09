---
title: A ChatGPT run does the work first, holds three items at once, and starts itself after setup
date: 2026-10-10
status: accepted
owner: Ari
---

# A ChatGPT run does the work first, holds three items at once, and starts itself after setup

Supersedes the share rule of "ChatGPT runs hourly overnight" (2026-10-05) and of PR 118:
ChatGPT's share is no longer three items submitted per 30 minutes.

## What happened

Ari onboarded a friend in ChatGPT on 2026-10-10:

1. Finn never ran when setup finished. Coast cannot start ChatGPT; nothing on the page did.
2. Run Finn now set up the nightly run and wrote nothing. The run prompt says "call whoami",
   whoami hands a new ChatGPT student `nightly.ask`, and the instructions opened with "first
   offer to set up their overnight runs". ChatGPT scheduled and ended its reply.
3. "Do the nightly run" answered three syllabi and stopped. list_work offered three; a
   syllabus answer, unlike a submit, said nothing about what was left.

## Decided (Ari, 2026-10-10)

- **The work comes first.** The instructions, the Run Finn now prompt, whoami's
  `nightly.offer` and whoami's ChatGPT description all say: on a run the student asked for,
  offer the schedule only after report_run. `nightly.ask` stays in the instructions' first
  512 characters.
- **Three open at once, refilled.** ChatGPT never holds more than `CHATGPT_SHARE` (3)
  unfinished items, which still guards against taking ten and writing none, but each one it
  submits frees the next in the same run. list_work's ChatGPT description says to call it
  again until it returns nothing, and a syllabus answer carries the same `queue` a submit does.
  The five hourly night runs stay; each now goes as far as ChatGPT will. Any claim in force
  counts toward the three, a Claude one too: a student uses one app, so this is accepted.
  The cap holds at the claim (Codex pass 1): get_item refuses a fourth while three are held,
  under a per-student lock, and list_work counts the whole queue whatever kind is asked.
  The page in ChatGPT counts what waits past the three as left, so a draining queue is progress.
- **Setup starts the first run.** In the chat, setup that just finished lands on
  `/?first=1`; for a ChatGPT student with no run yet, Today's Run Finn now carries
  `data-autorun` and the page presses it once. Claude's page is unchanged.
  Only one page gets the first run: it asks coast_write "first_run", set once per student.
- **Order unchanged.** Syllabi still come first; they set the AI policy that drafts quote.

## Not verified

No real ChatGPT conversation has run this. The acceptance is a fresh account set up in
ChatGPT, watched through its first run.
