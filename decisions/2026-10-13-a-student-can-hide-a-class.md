---
title: A student can hide a class from Coast, and show it again
date: 2026-10-13
status: accepted
owner: Ari
---

Source: Plane COAST-60, a `limit` a student's ChatGPT agent reported on 2026-10-13: the
student wanted to remove or hide classes, and Coast's tools exposed none. Ari approved the
plan the same day.

**Decision.** Hiding is the student's own `enrolments.dropped` flag, which migration 0001
made and nearly every read already honours (ingest, nightly, staging, feed, Today and the
dashboard, get_courses, careers, upload). No new column and no migration.

- The agent sets it with `coast_write` what `hide_course` / `show_course` (`course`: a code
  in any spelling, or the class's name); `coast_read` what `hidden_courses` lists them. One
  door, so Claude and ChatGPT both get it.
- Settings has a "Hide from Coast" list beside "Make notes for" (`/settings/hidden`), which
  the page in Claude may send too.
- A hidden class's unstarted items go, its syllabus reading too; one under way finishes,
  unlisted, as for an unticked class. list_work, get_item's claim and the night email's
  count leave it out.
- Hide, not delete: its Canvas data stays. Ingest stops fetching it but no longer reads the
  skip as Canvas dropping the class: `active` is Canvas's fact, `dropped` the student's, so
  showing it again is immediate.
- get_courses leaves a hidden class out instead of marking it, so no agent writes work for it
  by accident; `hidden_courses` is how it finds one to bring back.

- Today, the dashboard (drafts, notes, quizzes, week summaries, What Finn did) and the
  flashcard queue and its calendar blocks leave the class's work out; it stays stored, so
  showing the class brings all of it back. The night email counts none of its items, not
  even one claimed before the hide.

**Not changed.** The Google Docs mirror and the Anki export still carry a hidden class's
notes and cards: they are the student's own copies, and the mirror must not read a hide as a
deletion. Lookups keyed by a class already shown (grading scales, syllabus text) and the code
resolvers stay unfiltered. Two current classes sharing a code (a lecture and its lab) cannot
be told apart through the agent's door; it refuses rather than guess, and Settings lists each.
