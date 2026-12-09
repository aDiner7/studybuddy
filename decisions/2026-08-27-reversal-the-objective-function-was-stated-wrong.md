---
title: "REVERSAL: the objective function was stated wrong"
date: 2026-08-27
status: accepted
owner: Ari
---


**Supersedes the objective function in `CLAUDE.md` as originally written.**

**Was:** maximize `grade / hours_spent_on_school`.

**Now:** minimize `hours_spent_on_school` subject to `grade >= target + buffer`.

**Why:** the ratio form prefers 50% in one hour to 90% in twenty. It is not a
statement of what I want; it just happens to be easy to write down. The real
shape is a constrained minimization — defend a grade floor at the lowest hourly
cost. Everything downstream inherits this framing, so it had to be fixed at the
source.

**Cost:** `target` and `buffer` now have to be stated per course, and the buffer
is a guess until there is logged-hours data. Accepted; a guessed buffer is
honest, a wrong objective is not.
