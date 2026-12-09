---
title: The GPA card's third figure is the max the term can reach, not a typed target
date: 2026-09-06
status: accepted
owner: Ari
---

**Supersedes** the "term GPA a typed-in target needs" figure of
[a GPA card shows the percentage each class needs](2026-09-03-a-gpa-card-shows-the-percentage-each-class-needs.md).
The per-class thresholds, the term figure and the cumulative-at-this-pace
figure stand.

**Decision.** Ari, 2026-09-06: "make the target GPA whatever is
mathematically possible, the highest number, call it max GPA". The third
headline is now the ceiling: an A (the top of the points table) in every
credit this term, folded into the prior record. `max_cumulative()` in
`gpa.py` is the arithmetic. The line under it says how many scored classes
are already at the top, and nothing else -- no forecast, no move to make.

**What went.** `target_gpa` in `data/gpa.json` is no longer read; the
"smallest single move" line, which existed only to reach the typed target,
is gone from the card. `needed_term_gpa()` and `smallest_step()` stay in
`gpa.py`, tested, in case a target comes back.

**Cost.** A typed target could sit below the ceiling and ask less of the
term; the ceiling asks for straight A's by definition. Ari chose the ceiling
because it is the one number that needs no judgement to set.
