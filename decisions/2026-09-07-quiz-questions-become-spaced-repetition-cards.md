---
title: Quiz questions become spaced-repetition cards; due cards take a fifteen-minute block; Anki export
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, late on 2026-09-07: build spaced repetition now rather than after
launch (it was item 5 of the PRD's after-launch list). The shape is the
build spec's feature 8: every quiz question a note carries becomes an
SM-2 card; a review page shows the cards due today one at a time and
takes Again / Hard / Good / Easy; the due cards of a day are one
fifteen-minute block on the calendar feed at the start of the study
window; a tab-separated export loads into Anki for anyone who prefers it.

**What it is not.** No ranking of what to study, no forecast of a grade,
no card written by anything but the quiz the student's own Claude wrote.
The weekend review of the week's quizzes stands beside it.

**Cost.** Another surface to keep honest: a card whose note was rewritten
is retired and its successor starts fresh, so the schedule never quizzes
a question the note no longer contains.
