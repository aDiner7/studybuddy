---
title: When in the day study lands is a preference beside the Shabbat one
date: 2026-09-06
status: accepted
owner: Ari
---

## Decision

`data/study-preferences.json` gains `study_window`: `morning`, `afternoon` or
`evening`. Morning is 07:00 with the last start at 12:00, afternoon 13:00 to
18:00, and evening resolves to the two hour keys the file has always carried
(`evening_start_hour`, `latest_start_hour`), so a file that never named a
window plans exactly as before. The default is evening.

It is changed the ways the Shabbat decision is changed, minus the phone file:

- `scripts/study_plan.py --window morning|afternoon|evening` rewrites the one
  key, replans, rebuilds the board, and with `--write` carries the plan to the
  calendar.
- A three-segment control under the "I study on Shabbat" button on the board.
  It writes `study_window` into the same `prefs/study` document the button
  uses, and the page swaps between baked plans -- now six, three windows each
  way about Shabbat -- with no rebuild. Hidden until the store answers, like
  the button.

No phone file. Shabbat is decided on a Friday afternoon away from the Mac; a
study window changes once a semester.

## Why presets and not free hours

Three buttons fit the board. Anyone who wants 06:30 edits the JSON as they
always could, and "evening" is exactly that path.

## What this fixed on the way

`deconflict()` was called with its default evening hours by both the plan
script and the dashboard, whatever the preferences said. Invisible while the
file said 20 and 23; with a morning window it dragged every 07:00 block to
20:00. Both callers now pass the window's latest hour, and deconflict() no
longer snaps a day's first block to a fixed start: it keeps the start plan()
chose, which also stops a block plan() had stepped past a class or past
nightfall from being pulled back onto it. That changes the evening path too.

## Known gap, inherited

The board's `prefs/study` document is never read back into
`data/study-preferences.json`. The Shabbat button's docstring says it is, but
no code does it, so a decision made on the board changes the page and not the
calendar until the same decision is made on the Mac. The window control
inherits this. Closing it is a separate decision.
