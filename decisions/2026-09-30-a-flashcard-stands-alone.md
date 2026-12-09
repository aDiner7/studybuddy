---
title: A flashcard stands alone
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

Every flashcard must be answerable by a student who knows the material,
seeing the card and nothing else. Amends the spaced-repetition decision of
2026-09-07, which made one card per quiz question.

- **The brief says so.** `NOTES_FORMAT["quiz"]` tells the agent each
  question becomes a card read alone weeks later: it carries every number,
  scenario and definition it uses, never points at "the example above",
  "the diagram", "Figure 3" or "slide 12", never asks what the lecturer
  said or chose as an example, and has one short answer, stated first. A
  recorded lecture's quiz asks about the subject, never the lecture.
- **The connector refuses the rest.** `submit_notes` rejects a quiz
  question that leans on unseen context (`srs.leans_on`) and a "which of
  the following" question with no `choices`, naming the question, so the
  agent rewrites it in the same run.
- **The nightly build drops them.** `build_cards` skips a question that
  leans on its note, so cards already built from one are retired on the
  next night. The question stays in the Quizzes tab, beside its note,
  where it can be answered.
- **A card shows its choices.** Multiple-choice options were stored with
  the quiz and never reached the card; they are now lettered under the
  question, and existing cards are rewritten from the quiz each night.
- **A missed mock-paper question keeps its whole text.** Only its first
  line reached the card ("A firm faces the demand curve below."); now the
  question and everything under it up to the next question, heading, rule
  or answer section.

## Why

Ari, 2026-09-30: the flashcards asked questions no student could answer,
because they were written as a quiz under a note and shown without it. A
card that cannot be answered costs review time and teaches nothing, which
is a regression by the objective in CLAUDE.md.

## What it costs

Fewer cards from older notes until they are rewritten; the phrase test is
a regex and will miss some context-dependent questions and occasionally
refuse a sound one (the agent rewrites it). Old quizzes are not rewritten
automatically: `python -m coast_server.restage_notes --email <email>`
queues every chapter for a rewrite in the current format.
