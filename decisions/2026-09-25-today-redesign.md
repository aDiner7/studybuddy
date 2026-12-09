---
title: Today is rebuilt around the next class, the day, and what needs you
date: 2026-09-25
status: accepted
owner: Ari
---

## What changes

Ari's brief for the redesign (2026-09-25): Today "feels too plain" and has
"too much to scan". The mockups are the "Coast redesign" canvas; this is
their Today, built into `dashboard.py` and `coast.css`, after the contrast
pass of the same day.

- **Masthead.** The date as the page's headline in the serif, "Welcome
  back, <name>. <term>." under it in dim. The top line's date hides on
  Today. The serif moves from the greeting to the date; it is still the
  one serif on the page.
- **The band** keeps the next class alone as its heading, adds "in 40 min"
  when the class is today, and takes the summary of that class's last
  session as its right column on a desktop (under the class on a phone),
  with "Read notes". It was its own block under the band.
- **Your day** is a timeline on a desktop: 52 quarter hours from 08:00
  (earlier if the day is), classes and the student's own events as tinted
  blocks, deadlines as red marks with their time and title, the accent
  now-line. Placed by class (`.s<n>`, `.d<n>`) because the CSP allows no
  inline style. On a phone it is the same rows as before.
- **Needs you** replaces the two counts under the band (2026-09-23) and the
  "Due this week" list: the three soonest things owed in the next seven
  days, each with when in words, the course, the points, the draft's state
  and at most two links (the draft, the Canvas page). The heading's link
  says "3 of 7 this week · All assignments" when there are more.
- **The aside** stacks Written overnight and School mail (the mail was
  full-width between the band and the day).

## What it supersedes

The two counts of `2026-09-23-today-opens-on-a-picture-with-two-counts-under-it.md`
(the picture half was already undone on 2026-09-24). Due and mail are
still one step away: Needs you names what is due, and the mail is in the
aside.

## What does not change

No grade prediction or simulator: the redesign canvas's Status screen
shows a "What would move it" section, which the locked decision against a
grade simulator (CLAUDE.md, "Current phase") rules out. It is not built;
if it comes back it comes back as its own decision. Assignments, Review,
Notes, Status and Settings are untouched in this change, as is the local
build.
