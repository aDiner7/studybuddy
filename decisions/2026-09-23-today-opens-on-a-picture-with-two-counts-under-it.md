---
title: Today opens on a picture, with two counts under it
date: 2026-09-23
status: accepted
owner: Ari
---

## What changes

The next class on Today sits on a picture: one abstract image, the same
for every student, shipped with the app, with the class name and its
when-and-where in white on a flat dark scrim over it. Under the picture,
two counts side by side: how many things are due in the next seven days,
and how many class messages the agent's mail report holds, the same
number the School mail section shows. Tapping
Due opens the Assignments tab; tapping Mail opens the mail report on
Today. A zero renders as 0, not as a hidden tile.

Ari brought the shape on 2026-09-23 from a client-portal ad: a hero
photo with a greeting, and a small grid of counts under it, each a
door. The hosted app only. The local dashboard keeps its band.

## What it supersedes

DESIGN.md of 2026-09-13 said the ground is one flat colour and nothing
else, and recorded that a tint behind the next class was tried and turned
down. That line is replaced: the next class now carries the one picture
on the page. The "one band" rule stands in spirit, the band is now the
picture. Everything else in DESIGN.md holds: no cards, no borders around
groups, no gradients on elements. The scrim is a flat black at 40%, not a
gradient, and the count tiles are separated by spacing, not by lines.

## What it costs

Nothing per week: the page is read the same way, one glance. The image
is a 20 KB SVG under the same hashed `/static/` route as the stylesheet,
so the strict CSP needs no new source.

## What it does not do

No photo per course, no image the student picks, no count on the local
build, no change to the mail report. The mail count is the report's
count of messages about a class over the window the section keeps
(fourteen days for a class message), not one night's: it rises when the
agent reports and falls as messages age out; it is not the inbox.
The due count and the "Due this week" list are one query, so the list's
former cap of eight is gone: the figure above never exceeds the rows.
