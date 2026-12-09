---
title: The Inbox and Agent work leave Today
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29: "remove the inbox box and agent work box from the today
page". Today's right column is Ready for you, then Assignments (and Weekend
review on weekends).

- **The Inbox card goes.** The Inbox has its own tab in the nav, with its
  count. Mail is read and cleared there.
  - `_mail` stays for now, because it is tied up with the Inbox tab's work
    (the mail script, the Done redirect to `/?mail=1#mail`). It no longer
    renders on any page. Remove it together with those pieces.
- **Agent work goes.** What the agent ran is not the student's to act on:
  anything waiting on the student is in Ready for you, and anything the
  agent could not do is in the Inbox. `_runs`, its tests and its styles are
  deleted.
  - The "no run in three nights" banner still reads the agent's last run.

## Supersedes

The Inbox and Agent work cards of
`2026-09-29-today-in-two-columns.md`.
