---
title: "The week view is a day agenda, not a chip grid"
date: 2026-09-04
status: accepted
owner: Ari
---

The Week tab shows each day as a heading and a short list of full-width
rows -- time | name | room -- the shape the Today card already uses.
Consecutive free days collapse into one line.

**What happened.** Ari, 2026-09-04: "it's too much to look at and too
small." The grid was seven rows of inline mono chips at 11.5px, each one
filled, bordered and rounded, so seven things per day carried equal
weight; four of the seven days said "no classes" on a full row each while
the busy days wrapped five or six chips into a cloud; and on a phone the
label column took a third of the width, so a long course name broke over
three lines inside a pill.

**What was decided.**

- A day is a heading above its rows, not a label beside a chip column.
  The rows get the whole card on a phone; the names are 15px sans.
- A row has no fill, border or radius. Time in the mono face, dim; name in
  the course tint; room dim and right-aligned. A deadline keeps its tier
  colour as a left rule and bold `due HH:MM`, with the title in ink because
  the title is the point. A study block keeps its dashed brass rule.
- A run of free days is one row (`Sat 5 – Mon 7 · nothing scheduled`).
  This is what gives the busy days their room.
- The week stays a stacked agenda on every width. Day columns were
  considered and rejected: they fit more on screen by making each item
  narrower, which is the complaint.
- The course filter stays beside the week on a desktop, narrowed from
  250px to 200px.

**Consequence for the code.** Python (`week_rows()`) and the live script
(`paintWeek()`) both paint the grid from a per-day base of rows, and the
Shabbat button repaints through the same function instead of editing rows
in place -- a plan swapped into the middle of a collapsed run has to split
it, which per-row surgery cannot do. The five tests that pinned the
two-column `display:contents` grid are retracted; their reason (a label
column that had to line up across seven rows) no longer exists.
