---
title: "Drop rules are subset optimization, not per-item sorting"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** the simulator selects retained items by maximizing aggregate
`sum(earned) / sum(possible)` over the retained subset (Canvas's Kane/Kane
fractional selection), not by sorting items and dropping the tail.

**Why:** codex reviewed the design against Canvas's pinned `grade_calculator.rb`
and produced a counterexample verified by hand: A=0/1, B=100/1000000,
C=1000/1000 with `drop_lowest: 1` yields 0.11% under naive sorting and 99.90%
under Canvas. ~100 group points from one wrong sort key. This is the most
important finding in the project so far.

**Cost:** materially more implementation work than a sort, and the fast path
needs guarding — see [Binary search on `floor_score` is guarded, not abandoned](2026-08-27-binary-search-on-floor-score-is-guarded-not-abandoned.md).
`src/coast/leverage.py` is marked
`KNOWN WRONG` until it is rewritten against
`docs/codex-review-response.md` §1. Do not build on it.
