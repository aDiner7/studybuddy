---
title: The agent checks Coast's class suggestion for a Drive lecture
date: 2026-10-07
status: accepted
owner: Ari
---

## Decision

Supersedes one line of
`2026-10-07-finn-reads-lectures-from-the-students-drive.md`: Coast's timetable
answer is a suggestion, not the class. coast_read `lecture_class` now always
returns every class in `choices`, that campus day's ended classes first, latest
first, beside `course`, the suggestion (null when the timetable cannot tell).
The agent keeps the suggestion when the lecture's subject is that class's, takes
the class whose subject it is from `choices` otherwise, and files nothing when
none fits.

## Why

The first live check, on Ari's account the evening it shipped (v470): an Intro
to American Politics lecture (Wednesday 15:00-16:15) saved at 18:39, after The
Physical Universe (16:30-17:45) had ended, was answered as PHY-1021 with no
choices. Students save a lecture when they get round to it, often after the
next class, so "the class that ended last" is wrong as an answer and right only
as a first guess.

## What it costs

The class now rests on the agent's reading of the subject when the guess is
wrong, which can itself be wrong between two classes on close subjects. The
day's earlier classes come first in the list to keep that choice narrow.
