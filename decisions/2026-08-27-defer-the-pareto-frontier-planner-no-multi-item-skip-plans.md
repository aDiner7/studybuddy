---
title: "Defer the Pareto-frontier planner; no multi-item skip plans"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** compute per-item `conditional_grade_swing`, print the baseline, and
**refuse to emit any plan that skips more than one item.**

**Why:** per-item swings are non-additive — skipping one item can stop another
from being droppable, so summing two swings double-counts. The correct fix is
group-wise Pareto frontiers with cross-product joins, which is a large build for
a case I may never need. Honest single-item advice beats a silently wrong plan.

**Cost:** the tool cannot answer "can I skip both of these?". Build the frontier
only when I actually want to.
