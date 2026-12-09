---
title: Assignments groups by week and Status draws the score, after the Today redesign
date: 2026-09-25
status: accepted
owner: Ari
---

## What changes

Step 4 of the redesign ("Coast redesign" canvas), after the contrast pass
and the Today rebuild of the same day.

- **Assignments** opens on a title in the serif and one line of where
  things stand: how many are open, how many are due in the next seven
  days, how many drafts are ready. The list splits into "Next 7 days" (the
  countdown's window, rows as before) and "Later" (one compact line each,
  no "not staged yet" line). The class rail filters inside the groups and
  hides a group with nothing for the class picked. The row's links, the
  countdown and the draft's state are unchanged.
- **Status** sets its GPA sentence in the serif. Each class shows its
  letter large over the score, and a bar from 50% to 100% with a quiet
  line at its letter's floor and the next letter named at its floor; grey
  when the class is not counted. Attendance keeps its word, now with a
  check or a warning, and adds one dot per absence the syllabus allows,
  the estimate used filled. `status.Row` carries the figures behind the
  words (score, letter, floors, allowance, estimate) so the page draws
  them instead of parsing its own strings.

## What does not change

Nothing is predicted. The bar marks thresholds the scale already has, as
the "percentage the next letter needs" column always did
(`2026-09-03-a-gpa-card-shows-the-percentage-each-class-needs.md`). The
canvas's "What would move it" section is not built: it is the grade
simulator CLAUDE.md's locked decisions rule out. Column headings, the
professor line and every figure's wording stay.
