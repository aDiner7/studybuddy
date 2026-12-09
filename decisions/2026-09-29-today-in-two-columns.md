---
title: Today in two columns, the next item centred
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29, with his answers to four questions. The plan is
`00-inbox/2026-09-29-today-two-columns-plan.md`.

- **The next item.** The band shows whatever comes next on the day: the
  next class, the student's own calendar event, or a deadline, whichever
  starts first after now.
  - Its title is centred at the top, with one line under it: "Next class",
    "Your calendar" or "Due", then when, where and how soon.
  - Only a class shows its last lecture's summary, centred below with Read
    notes, and only when a summary exists. An event or a deadline has none.
  - A deadline's title is red.
- **Two columns from 900px.**
  - **Left:** Your day, now vertical: the hours down the side, a 16px row per
    quarter hour, blocks in the lane, deadlines as red rules across it, and
    now as a tag in the hours. An event under an hour keeps at least two
    rows, with its name and time on one line.
  - **Right:** cards, in this order: Assignments (was Needs you), Inbox (was
    School mail), Agent work (was Runs), and Weekend review on weekends.
- **Phone order.** Next item, Assignments, Your day (its rows), Inbox,
  Agent work.
- **The cards** are 1px rule borders, 14px radius and 16px by 20px padding.
  They are an exception to DESIGN.md's "No containers", for Today's right
  column only.

## Supersedes

- The band of 2026-09-25: the next class alone, with its last session in
  the right column.
- The horizontal timeline of 2026-09-25: the now tag's start and end
  variants, and labels reversed late in the window.
- The line of 2026-09-16 that the student's own calendar is "never the
  headline".
- The one-column Today of the sky-blue blend.
- The names Needs you, School mail and Runs.
