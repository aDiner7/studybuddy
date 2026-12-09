---
title: "Binary search on `floor_score` is guarded, not abandoned"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** keep binary search for groups with only `drop_lowest` or only
`drop_highest`; fall back to exhaustive search when both are set.

**Why:** monotonicity of group score in a single item's score was *proved* for
low-only and high-only, and disproved for the mixed case. Abandoning the fast
path everywhere would be an overcorrection.

**Cost:** two code paths and a predicate that must be right. A wrong predicate
silently returns a wrong floor, so the mixed case is the default and the fast
path is the opt-in.
