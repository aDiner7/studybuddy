## Verdict: request changes

Do not implement the contract in [leverage.py](src/coast/leverage.py:31) as written. It has four grade-risk defects:

- Canvas does not drop by individual score ratio.
- Mixed `drop_lowest` + `drop_highest` makes the simulator non-monotonic.
- Zero-point extra credit and weights above 100 are modeled incorrectly.
- Per-item marginal values are not a safe multi-assignment plan.

Simulation is still the right evaluation primitive. The mistake is treating independent simulations as an optimizer.

## 1. Canvas drop rules

Verified against Canvas’s current open-source [server grade calculator](https://github.com/instructure/canvas-lms/blob/1c9f0bb8013ed69c4f2efe11fd483025469b7e6c/lib/grade_calculator.rb) and [client calculator](https://github.com/instructure/canvas-lms/blob/1c9f0bb8013ed69c4f2efe11fd483025469b7e6c/ui/shared/grading/AssignmentGroupGradeCalculator.ts).

The assumption at [leverage.py:35](src/coast/leverage.py:35) is false. Canvas does not sort assignments by `earned / possible`.

For `drop_lowest`, Canvas chooses the retained subset that maximizes:

\[
\frac{\sum earned}{\sum possible}
\]

For `drop_highest`, it chooses the retained subset that minimizes that aggregate ratio. `never_drop` items are fixed in the retained set.

Canvas avoids enumerating every combination using the Kane/Kane fractional-selection algorithm. For a candidate aggregate grade \(q\), each item is ranked by:

\[
earned_i - q \times possible_i
\]

It binary-searches \(q\), selecting the highest residuals for `drop_lowest` and lowest residuals for `drop_highest`.

When both rules exist, Canvas applies them sequentially:

1. Select the best subset after `drop_lowest`.
2. From that subset, select the worst subset after `drop_highest`.

That is not one global optimization.

Detailed equivalent pseudocode:

```text
function apply_canvas_drop_rules(items, rules):
    low = rules.drop_lowest or 0
    high = rules.drop_highest or 0
    never_ids = normalized_set(rules.never_drop or [])

    if low == 0 and high == 0:
        return items

    fixed = items whose assignment_id is in never_ids
    candidates = all remaining items

    if candidates is empty:
        return fixed

    # Canvas always retains at least one droppable assignment.
    low = min(low, len(candidates) - 1)

    # Canvas cancels drop_highest rather than dropping everything.
    if low + high >= len(candidates):
        high = 0

    sort candidates by numeric assignment_id  # deterministic tie behavior

    keep_after_low = len(candidates) - low
    kept = select_extreme_aggregate_ratio(
        candidates=candidates,
        fixed=fixed,
        keep_count=keep_after_low,
        mode=MAXIMIZE,
    )

    keep_after_high = keep_after_low - high
    kept = select_extreme_aggregate_ratio(
        candidates=kept,
        fixed=fixed,
        keep_count=keep_after_high,
        mode=MINIMIZE,
    )

    return kept + fixed


function select_extreme_aggregate_ratio(candidates, fixed, keep_count, mode):
    if len(candidates) <= keep_count:
        return candidates

    pointed = all candidate and fixed items where possible > 0
    unpointed = all candidate and fixed items where possible == 0

    if pointed is empty:
        sort candidates by earned, then assignment_id
        if mode == MAXIMIZE:
            return highest keep_count
        else:
            return lowest keep_count

    q_low = minimum(earned / possible for pointed)

    if unpointed is empty:
        q_high = maximum(earned / possible for pointed)
    else:
        pointed_possible = sum(possible for pointed)
        pointed_earned = sum(earned for pointed)
        extra_credit = sum(earned for unpointed)
        q_high = (
            max(pointed_possible, pointed_earned) + extra_credit
        ) / pointed_possible

    max_possible = maximum(possible across candidates and fixed)
    threshold = 1 / (2 * keep_count * max_possible^2)

    while q_high - q_low >= threshold:
        q = (q_low + q_high) / 2

        for candidate in candidates:
            candidate.residual = candidate.earned - q * candidate.possible

        if mode == MAXIMIZE:
            selected = highest keep_count residuals
        else:
            selected = lowest keep_count residuals

        F = sum(item.earned - q * item.possible for item in selected)
        F += sum(item.earned - q * item.possible for item in fixed)

        if F < 0:
            q_high = q
        else:
            q_low = q

        stop if midpoint no longer changes due to floating-point precision

    return selected
```

### Naive divergence

Consider `drop_lowest: 1`:

| Item | Earned | Possible | Individual ratio |
|---|---:|---:|---:|
| A | 0 | 1 | 0% |
| B | 100 | 1,000,000 | 0.01% |
| C | 1,000 | 1,000 | 100% |

Naive ratio sorting drops A:

\[
1100 / 1{,}001{,}000 = 0.1099\%
\]

Canvas drops B:

\[
1000 / 1001 = 99.9001\%
\]

The divergence is 99.79 group percentage points. It can approach 100 points. In a 20%-weighted group, the course-grade error can approach 20 points.

## 2. `points_at_stake` and drop switching

For one item with all other scores fixed, the two simulations correctly capture drop switching.

Example, `drop_lowest: 1`:

| Item | Full scenario | Zero scenario |
|---|---:|---:|
| Target X | 100/100 | 0/100 |
| Y | 0/1 | 0/1 |
| Z | 100/100 | 100/100 |

At full credit, Canvas drops Y:

\[
200/200 = 100\%
\]

At zero, Canvas drops X:

\[
100/101 = 99.0099\%
\]

Thus `points_at_stake(X) = 0.9901` group points, not X’s nominal weight. That calculation is correct.

What is wrong is the name and downstream interpretation. It is a conditional full-to-zero endpoint swing under one specific baseline, not stable “points at stake.” Rename it to something like:

```text
conditional_grade_swing(item, baseline_plan)
```

The baseline must be printed with the result.

With mixed low/high rules, even “full is best, zero is worst” is false. For:

```text
drop_lowest = 1
drop_highest = 1

X = x / 1       # target
B = 0 / 2
C = 3 / 3
D = 3 / 7
```

Canvas produces:

- `X = 0`: 37.5%
- `X = 1`: 33.33%

So `simulate(full) - simulate(zero) = -4.17` points. Full credit changes the first-stage dropped assignment and lowers the final Canvas grade.

## 3. Per-item ranking is unsafe as a plan

It can fail in either direction depending on the baseline.

Suppose `drop_lowest: 1`, one completed assignment is `100/100`, and pending X and Y are each worth 100 points.

If the baseline assumes other work is completed:

```text
stake(X | Y=100) = 0  # X=0 is dropped
stake(Y | X=100) = 0  # Y=0 is dropped
```

The ranking says both are skippable. Skip both and only one zero is dropped:

\[
100/200 = 50\%
\]

If the baseline instead treats every other pending assignment as zero, each item appears worth 50 points, but doing both improves the grade by only 50 total. The independent numbers then double-count value.

Do not use a greedy knapsack as the correctness solution. Grade value is non-additive and not reliably submodular, so greedy has no guarantee.

The actual objective should also change. `maximize grade / hours` can prefer 50% in one hour over 90% in twenty hours. What you want is:

```text
minimize expected hours
subject to:
    mechanical_grade >= target + safety_buffer
    probability(actual_grade < target) <= risk_tolerance
```

For the personal scale, use discrete action modes and group-local Pareto frontiers:

```text
for each remaining assignment:
    actions = [
        (SKIP, expected_score=0, hours=0),
        (SATISFICE, expected_score=s, hours=h_s),
        (FULL, expected_score=f, hours=h_f),
    ]

for each assignment group:
    group_frontier = empty

    for each combination of one action per remaining item in group:
        group_grade = simulate_group(combination)
        hours = sum(action.hours)
        record (hours, group_grade, actions, dropped_ids)

    remove dominated records:
        A dominates B if
            A.hours <= B.hours
            A.grade >= B.grade
            and at least one comparison is strict

course_frontier = [(hours=0, no group choices)]

for each group_frontier:
    candidates = cross_product(course_frontier, group_frontier)

    for each candidate:
        candidate.course_grade = combine_groups_with_canvas_weights(candidate)

    prune candidates dominated by lower hours and higher course grade
    course_frontier = candidates

valid = plans where course_grade >= target + safety_buffer
return minimum-hours valid plan
```

With \(m\) modes and \(N\) assignments, naive global enumeration costs \(m^N\). Group decomposition costs approximately:

\[
\sum_g m^{n_g}
\]

plus the pruned frontier joins. For `skip/do`, 20 assignments globally means \(2^{20}=1,048,576\) plans—already feasible offline. Group decomposition should be substantially smaller.

A recomputing greedy planner costs roughly \(O(N^2 \times simulate)\), but it remains a heuristic. It is acceptable only as a fallback clearly labeled non-optimal.

## 4. Binary search is not generally valid

For only `drop_lowest`, monotonicity holds. For every feasible retained subset \(S\):

\[
g_S(x)=\frac{a_S + I[item\in S]x}{b_S}
\]

is nondecreasing in \(x\). Canvas returns the maximum over these functions, and a maximum of nondecreasing functions is nondecreasing.

For only `drop_highest`, Canvas returns the minimum over the same kind of nondecreasing functions. The minimum is also nondecreasing.

Nonnegative group weighting preserves monotonicity.

But the proof fails when both rules exist because the feasible family used by the second optimization depends on the winner of the first.

Strict counterexample:

```text
drop_lowest = 1
drop_highest = 1

A = x / 1
B = 1 / 1
C = 1 / 2
D = 2 / 2
```

- At `x = 0`, Canvas drops A then D: retained `B+C = 2/3 = 66.67%`.
- At `x = 0.25`, Canvas drops C then D: retained `A+B = 1.25/2 = 62.5%`.

Raising A lowers the grade.

For Weekend 1:

```text
if group.drop_lowest > 0 and group.drop_highest > 0:
    floor_score = UNKNOWN
    reason = "Canvas mixed drop rules are non-monotonic"
else:
    use conservative binary search
```

If a floor is mandatory, scan ascending score quanta:

```text
function floor_score_nonmonotonic(item, target, quantum=0.01):
    if item has no defensible maximum score:
        return UNKNOWN

    score = 0
    while score <= item.maximum_score:
        if simulate(item.score = score) >= target:
            return score
        score += quantum

    return IMPOSSIBLE
```

This costs at most `points_possible / quantum` simulations per item and returns the true lowest grid score even with disconnected passing intervals.

## 5. Additional contract defects

### Critical: zero-point assignments are extra credit

[ScoredItem.counts](src/coast/leverage.py:80) excludes `points_possible == 0`. Canvas does not. Zero-point assignments can add earned points without adding denominator points.

The API finding says zero-point work corrupts math “if ignored”; it does not say to exclude it.

Consequences:

- Preserve zero-point items.
- Permit scores above `points_possible`.
- “Full credit” for a zero-point item is undefined. Require a configured attainable maximum or return unknown leverage.

### Critical: weights above 100 are not renormalized down

[leverage.py:40](src/coast/leverage.py:40) says remaining weights are renormalized. Canvas actually does:

```text
raw = sum(group_ratio * group_weight)
active_weight = sum(active group weights)

if active_weight == 0:
    grade = null
else if active_weight < 100:
    grade = raw * 100 / active_weight
else:
    grade = raw
```

A 120% active total remains 120%; Canvas uses this for extra-credit weighting.

### Required fields and modes still missing

The simulator needs hard-fail handling for:

- `excused` submissions, which Canvas excludes.
- Pending-review work, which current grade excludes.
- Student visibility/unpublished assignments.
- Posted versus unposted grades.
- Weighted grading periods. If present and unsupported, do not emit verdicts.
- Scores above possible and potentially negative scores.
- Numeric ID normalization for `never_drop`.
- Canvas’s “retain at least one” and mixed-drop exhaustion behavior.
- Deterministic assignment-ID tie ordering.
- Exact internal arithmetic and Canvas-compatible rounding only at output.

Curves and unknown penalties cannot be given a defensible numeric probability without evidence. Do not invent a distribution. Surface three layers instead:

```text
mechanical_canvas_grade: exact simulator result
policy_scenarios:
    on_time
    known late penalty
    user-entered curve/cutoff
unknowns:
    unobserved curve
    discretionary adjustment
    unmodeled policy
recommendation:
    SKIP only if every supported scenario remains above target + buffer
```

If the curve or penalty can cross the target and is unknown, the verdict should be `UNKNOWN`, not `SKIP`.

## 6. Current-total parity is necessary but insufficient

A single displayed course total can match while the implementation is wrong because:

- All current assignments may have equal point values, never exercising the optimizer.
- No current item may trigger a drop switch.
- Errors in different groups can cancel.
- Two-decimal rounding can hide smaller discrepancies.
- Current score does not exercise final/ungraded behavior.
- The selected dropped IDs may be wrong even when the aggregate happens to match.
- It does not exercise hypothetical score paths used by `floor_score`.

Required acceptance suite:

1. Compare real Canvas current and final totals.
2. Compare every assignment-group earned total, possible total, and percentage.
3. Compare dropped assignment IDs for current and final.
4. Exercise Canvas What-If scores that deliberately cause dropped assignments to switch.
5. Include fixtures for:

   - Unequal-point optimal dropping.
   - `never_drop`.
   - Low and high rules separately and together.
   - Drop counts equal to or exceeding eligible item counts.
   - Zero-point extra credit.
   - Scores above possible.
   - Excused and ungraded submissions.
   - Empty current groups.
   - Active weights below, equal to, and above 100.
   - Tie ordering.
   - Weighted grading periods, or an explicit rejection test.

6. For groups of at most eight items, compare the fast Kane-style optimizer against exhaustive subset enumeration.
7. Property-test monotonicity for no-drop, low-only, and high-only cases.
8. Property-test the mixed-rule counterexample so binary search cannot be reintroduced accidentally.
9. Run in shadow mode before issuing `SKIP`: record predictions, wait for actual Canvas updates, and compare predicted versus observed deltas.

The existing test scaffold is not a gate. [tests/test_leverage.py:9](tests/test_leverage.py:9) passes a nonexistent `weight` argument to `LeverageItem`; direct construction raises `TypeError`. The only drop test is an unconditional `xfail`.

The implementation order should be: fix the contract, build the exhaustive small-group oracle, implement Canvas-compatible dropping, establish group-level parity, then build the set planner. Per-item `SKIP` verdicts should remain disabled until those gates pass.