# Codex review request — Canvas Agent grading simulator

Be adversarial. Skip praise. I want the flaws.

Repo context: read `CLAUDE.md`, `docs/api-findings.md`, `docs/DECISIONS.md`, and
`src/coast/leverage.py` before answering. The Canvas API questions in the
previous version of this doc have been answered and folded into
`docs/api-findings.md` — do not re-litigate them. What follows is what is still
genuinely open.

## What I am building

A personal agent over my college's Canvas LMS whose objective function is
**maximize `grade / hours_spent_on_school`** — not maximize grade. Its core job
is to tell me *what not to do*: which assignments I can skip or half-do because
they cannot meaningfully move my final grade. Reclaimed hours go to my startup.

Everything rests on one component: a simulator that reproduces Canvas's grading
algorithm. If it is wrong, the tool confidently tells me to skip something that
costs me a letter grade. That is the failure mode I need you to hunt.

## The design under review

Instead of an analytic formula, marginal value is computed by simulation:

```
points_at_stake(item) = simulate(state with item at full credit)
                      - simulate(state with item at zero)

floor_score(item, target) = binary search over [0, points_possible]
                            for the lowest score where simulate() >= target
```

The algorithm `simulate()` must implement:

1. Exclude items where `omit_from_final_grade` is true, `grading_type` is
   `"not_graded"`, or `points_possible` is null or 0.
2. Per assignment group, apply `rules`: `drop_lowest` / `drop_highest`, never
   dropping ids listed in `never_drop`. Keys are omitted (not zeroed) when unset;
   `rules` itself may be null.
3. If `course.apply_assignment_group_weights` is false, ignore `group_weight`
   entirely: grade = total_earned / total_possible across all groups.
4. If true: grade = Σ over groups of `(group_weight/100) × (earned/possible)`.
   Groups with no graded items are excluded and remaining weights renormalized.
   Weights are not guaranteed to sum to 100.
5. `current` excludes ungraded items; `final` treats them as zero.

## Questions, in priority order

**1. Is drop-rule handling correct, and by what criterion does Canvas drop?**
I assume Canvas drops by score *ratio* (`score/points_possible`), not raw points.
Verify. Then: Canvas's actual implementation is not a simple sort-and-drop — with
unequal `points_possible` across a group, the choice of which score to drop to
maximize the student's grade is a small optimization problem, and I believe
Canvas solves it non-greedily. Describe the real algorithm. Where does naive
"drop the lowest ratio" diverge from it, and how large can the divergence get?

**2. Break `points_at_stake` on the drop-rule interaction.** With `drop_lowest: 1`,
scoring zero on an item may cause a *different* item to stop being dropped, so
the difference between best and worst case is not that item's weight at all.
Does the two-simulation difference actually capture this correctly, or is there a
case where it reports a misleading number? Construct one.

**3. Non-independence.** `points_at_stake` is computed per item holding all
others fixed. If I skip three low-leverage items, the marginal cost of the third
is not what its individual number said — dropping one makes the others no longer
droppable. Is per-item ranking therefore actively misleading as a *plan*? Should
this be a greedy knapsack over the set of remaining work instead, and if so what
does that cost in complexity?

**4. Binary search on `floor_score`.** Is `simulate()` monotonic in a single
item's score? I believe yes, but drop rules make me uneasy — if raising a score
changes which item gets dropped, could the final grade be non-monotonic, and
would binary search then return a wrong floor? Prove it or break it.

**5. Where else is this wrong?** Curved grading and late penalties are applied
by the instructor outside anything the API exposes, so the simulator is blind to
both. How badly does that undermine the whole approach? Is there a defensible way
to surface uncertainty rather than a false-precision number?

**6. The acceptance test.** My plan: the simulator must reproduce the totals
Canvas already displays for my real courses before anything downstream is
trusted. Is that sufficient? What would it fail to catch — and what should I add?

## Ground rules

Give concrete alternatives, not just objections. Where you disagree, say what you
would do instead and what it costs. Detailed structured pseudocode, not
high-level sketches. If you think simulation is the wrong design, say so and
defend the alternative.
