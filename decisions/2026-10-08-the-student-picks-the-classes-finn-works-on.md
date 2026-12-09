---
title: The student picks the classes Finn works on
date: 2026-10-08
status: accepted
owner: Ari
---

## Decision
A student ticks the classes their agent writes for. A "Make notes for" list of this
term's classes sits on the Meet Finn setup page, which opens inside Claude, and the
same list is in Settings. Every class starts ticked. For an unticked class:

- the night stages no notes, homework drafts or mock exams, and list_work offers none;
- its queued items are deleted, while one being written (claimed) and finished work stay;
- its syllabus is still read, and the class stays on Today and the calendar, because
  deadlines, weights and the AI policy come from that reading;
- a lecture the student hands the agent is still filed (submit_handed_notes).

Ticking a class again restages its work at the next run.

## Why
Each item an agent writes uses the student's own Claude or ChatGPT allowance. Writing
notes for a class they will never study spends that allowance and returns no hours.

## How
- `enrolments.finn_on boolean NOT NULL DEFAULT true` (migration 0100).
- The filter is added to the staging joins (`stage_homework`, `stage_uploaded`,
  `stage_notes`, `stage_mock_exams`) and to `list_work`.
- `staging.choose_classes` is the one writer, used by both forms.
- The list is a fieldset on the existing Meet Finn page, not a step of its own. That
  page's goal gate already marks it done, so no step was added or renumbered.
