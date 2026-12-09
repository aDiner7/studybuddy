---
title: Easy does not come back, and the rest come back in days
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

The flashcard schedule keeps SM-2's ease and takes Ari's intervals. Amends
the spaced-repetition decision of 2026-09-07, which scheduled by SM-2 as
written.

- **Bad** (it was Again): the card starts over and is due tomorrow.
- **Easy**: the card is known and is never due again (`srs.NEVER`). It is
  not retired: it stays in its deck, is counted there, can be gone through,
  and is in the Anki export. A miss ticked on a mock paper makes it due
  again.
- **Hard** and **Good**: two and four days the first time. After that Good
  multiplies the interval by the card's ease and Hard by 1.2, a day more at
  the least.
- **The buttons** read Bad, Easy, Good, Hard, left to right, and the keys
  1 to 4 follow them. The way back from a card reads Back.

## Why

Ari, 2026-09-30, on the live page: all four buttons said "tomorrow". SM-2's
first interval is one day whatever the grade, so on a new card the grade
changed nothing he could see, and a card he knew cold still came back the
next day. "Easy doesn't come back, the rest come back in a few days." Fewer
reviews of what is already known is hours returned.

## What it costs

A card graded Easy by a slip never returns on its own; going through the
deck is the only place it is seen again. The two and four days, and Hard's
1.2, are the agent's numbers for "a few days", not Ari's: change `FIRST`
and the factor in `srs.review` if they are wrong. Bad next to Easy, in the
order Ari asked for, puts the two buttons with the most different effect
side by side. Cards already graded keep the dates SM-2 gave them.
