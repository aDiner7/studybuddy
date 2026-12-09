---
title: "Semantics fixes from the codex review"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decisions**, all against Canvas's actual behavior:

- Zero-point assignments are **extra credit**, not exclusions.
  `ScoredItem.counts` filtering on `points_possible == 0` is wrong.
- Group weights **above 100 are not renormalized down**. Canvas scales up only
  when active weight < 100; >=100 is left alone for extra-credit weighting.
- `never_drop` IDs need numeric normalization before comparison.
- Canvas retains at least one item per group regardless of drop rules.
- `excused` must be handled explicitly.
- `points_at_stake` is renamed **`conditional_grade_swing`**, and the baseline it
  was computed against is printed with it every time. It is a conditional
  endpoint swing, not a stable property of the assignment.

**Deferred, not blocking:** posted-vs-unposted, pending review, visibility.

**Cost:** none of these are hard; all of them are silently wrong today.
