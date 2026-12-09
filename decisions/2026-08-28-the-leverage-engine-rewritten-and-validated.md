---
title: "The leverage engine, rewritten and validated"
date: 2026-08-28
status: accepted
owner: Ari
---


`leverage.py` was marked KNOWN WRONG on 2026-08-27. It is now rewritten on top
of a new `grading.py` that reproduces Canvas's real algorithm, and all four
grade-risk defects from `docs/codex-review-response.md` are addressed.

**1. Drop selection is subset optimisation.** `apply_drop_rules()` implements
Kane/Kane fractional selection: binary-search a candidate ratio q, rank items by
`earned - q * possible`, keep the extreme subset. `drop_lowest` maximises the
aggregate, `drop_highest` minimises it, and the two are applied **sequentially**
as Canvas does, not as one global optimisation. The review's counterexample is a
test: with `drop_lowest: 1` over A=0/1, B=100/1000000, C=1000/1000, naive ratio
sorting drops A for 0.11% while Canvas drops B for 99.90%.

Also implemented: `never_drop` fixed in the retained set with numeric id
normalisation, at-least-one-droppable-item retained, and `drop_highest`
cancelled rather than emptying a group.

**2. Zero-point items are extra credit.** `ScoredItem.counts` no longer filters
`points_possible == 0`; such items add earned points without adding possible
ones. Excused, `omit_from_final_grade`, `not_graded` and ungraded items are
excluded.

**3. Weights ≥ 100 are not scaled down.** Canvas scales up only when the active
weight is under 100; ≥ 100 is left alone, which is how extra-credit weighting is
expressed. Groups with no graded items drop out of the weighting entirely.

**4. `points_at_stake` is now `conditional_grade_swing`** and returns a `Swing`
carrying the **baseline** it was computed against — it is an endpoint swing under
one specific plan, not a stable property of the assignment.

**Two refusals, both load-bearing:**

- `floor_score()` raises on a group with **both** drop rules. That combination is
  non-monotonic so a binary search is invalid; monotonicity was proved for
  low-only and high-only, and those keep the fast path.
- `verdict_for()` **raises rather than returning SKIP** until shadow mode has run
  clean for three weeks. `allow_skip=False` gives the honest fallback,
  SATISFICE.

**No multi-item planner, deliberately.** Per-item swings are not additive:
skipping one item can stop another being droppable, so summing two double-counts.

**Validation.** The simulator reproduces Canvas's reported `current_score` on all
six corpus courses to within 0.01 (COM-1310: simulator 63.5921 vs Canvas 63.59).
The suite is 173 tests with **no xfails** — the placeholder drop-rule test that
had been an unconditional `xfail` since the scaffold now passes for real.

**Honest scope, unchanged:** the corpus still contains zero drop rules and zero
weighted groups, so the paths that can actually cost a grade are covered by
constructed tests and the review's worked examples, not by real data. A test
asserts that emptiness, and failing it later is good news.

**Live output on real graded data** (COM-1310, unweighted, target 65):

    Test 2                  full 68.57  zero 58.61  swing 9.96  floor 64   do
    Quiz 1                  full 63.79  zero 63.39  swing 0.40  floor  -   SKIP withheld

The low-swing tail is exactly what the tool exists to find — and it will not say
SKIP out loud until shadow mode has earned it.
