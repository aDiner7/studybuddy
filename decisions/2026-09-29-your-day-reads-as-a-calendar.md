---
title: Your day reads as a calendar
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29, on the vertical day of "Today in two columns": "it looks
like shit". This is a taste pass. The layout stays as it was.

- **Your day is a card**, like Assignments, Inbox and Agent work beside it.
  One shape system for the page.
- **Hour lines** run across the whole lane, with each label centred on its
  line and a faint dashed half hour between them.
- **Blocks** sit on an opaque tint of their course, with 8px corners, a 3px
  inset bar and 2px between neighbours. The student's own events use a
  neutral tint.
- **What has ended** (`.past`, set when an item ends at or before now) is
  paler rather than see-through, so the lines stay behind it. A deadline
  already passed is dimmed.
- **Now** is a tag in the hours, with a thin accent line that runs behind
  the blocks. It shows in empty time and never covers a class, which keeps
  Ari's 2026-09-28 rule.
- **A short item** keeps its name; its time gives way first.
- **The calendar offer on Today** ("Add to iPhone calendar", "Add to Google
  Calendar") is a `<div>`, not a `<p>`. A paragraph cannot hold forms, so the
  browser closed it early and the buttons stacked.

## Amends

`2026-09-29-today-in-two-columns.md`, on how the day looks. Where the day
sits on the page is unchanged.
