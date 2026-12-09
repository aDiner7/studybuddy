---
title: The day timeline stretches to hold the whole day
date: 2026-09-25
status: accepted
owner: Ari
---

## What changes

Your day on Today was always 13 hours from 08:00 (earlier if the day
started earlier), and anything outside that window was clamped to its edge.
Codex's review of the redesign reproduced a 22:00–23:00 class drawn as a
quarter hour at 20:45. The window now runs from 08:00 (earlier if the day
is) to 21:00 at the least, or later to the hour a class ends in (rounded
up) or the hour that holds a deadline's quarter, and never past midnight. The day carries `.h<hours>` (13 to 24),
and the stylesheet sets the grid's columns for each.

The same review found a deadline late in the window drew its reversed
label a quarter hour to the right of its time. The label now takes the
twelve quarters before its mark, so its right edge is the quarter hour the
deadline falls in, the same line a normal label starts from.

## Why

Ari chose stretching over listing out-of-hours events beside the grid: the
timeline should show the day as it is, not a clipped version of it.

Amends the timeline window of
[Today is rebuilt around the next class](2026-09-25-today-redesign.md).
