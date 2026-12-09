---
title: A quiz answer sits behind a button
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

A quiz question, in the Quizzes tab and in the reader's self-test alike,
is drawn by one function (`dashboard._quiz_question`):

- its number hanging in the margin, the question in ink at 600;
- a multiple-choice question's options as a lettered list under it, in
  ink, only the letter dim;
- a "Show answer" button under that, which becomes "Hide answer". It is
  the summary of a `<details>`, so it opens by keyboard and without script;
- the answer in ink under a small "Answer" label, on the accent's edge.

Questions are separated by hairlines; nothing sits in a box.

## Why

Ari, 2026-09-30: the question itself was the control, which nobody
guesses; the answer was `--dim` grey, the one line on the row meant to be
read; and the Quizzes tab dropped a question's choices. The same evening
the self-test inside Read notes ran off the page, because
`.nlinks .rdr summary` styled every question as the Read notes button.

## What it costs

A question takes more height than a one-line disclosure. The options are
read, not picked: no right/wrong marking, which would need script and a
stored correct option per question.
