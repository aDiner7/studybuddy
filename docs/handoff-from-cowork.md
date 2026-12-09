# Handoff from the Cowork session — 2026-08-27

Everything the cloud session knew that is not already in `CLAUDE.md`,
`docs/api-findings.md`, or `docs/DECISIONS.md`. Read this once, then work from
those three files.

## State of play

The repo is correct scaffolding with a **known-wrong** leverage engine. Nothing
is runnable yet: no `.venv`, no `.env`, no Canvas token. Three commits, clean
tree, plus an untracked `docs/codex-review-response.md` that should be committed.

What has actually been established:

- Canvas API assumptions verified against Instructure docs → `docs/api-findings.md`.
  Three original assumptions were wrong and are already fixed in
  `canvas_client.py` (throttling is 403-with-body not 429; permission denials are
  401 not 403; `per_page` has no documented max).
- The grading/leverage design was reviewed by codex against Canvas's actual
  open-source `grade_calculator.rb` → `docs/codex-review-response.md`. Verdict:
  request changes. Four grade-risk defects.
- Distribution model reversed: bring-your-own-token violates Canvas API Policy.
  Personal use only. See `DECISIONS.md`.

## Codex review: what to accept, moderate, and defer

The review is high quality and cited a pinned commit rather than reasoning from
docs. Assessment of each finding:

**ACCEPT IN FULL**

1. **Drop selection is subset optimization, not per-item sorting.** Canvas picks
   the retained subset maximizing aggregate `Σearned/Σpossible` via Kane/Kane
   fractional selection. The counterexample was verified by hand: with A=0/1,
   B=100/1000000, C=1000/1000 and `drop_lowest:1`, naive sorting yields 0.11%
   and Canvas yields 99.90%. ~100 group points from one wrong sort key. This is
   the single most important finding in the project so far.
2. **Mixed drop_lowest + drop_highest is non-monotonic**, so binary search on
   `floor_score` is invalid there. Note the useful half: monotonicity was *proved*
   for low-only and high-only, so the fast path survives. Guard, do not abandon.
3. **Zero-point assignments are extra credit**, not exclusions. `ScoredItem.counts`
   is wrong to filter `points_possible == 0`.
4. **Weights above 100 are not renormalized down.** Canvas scales up only when
   active weight < 100; ≥100 is left alone for extra-credit weighting.
5. **Rename `points_at_stake` → `conditional_grade_swing`** and always print the
   baseline it was computed against. It is a conditional endpoint swing, not a
   stable property of the assignment.
6. **Current-total parity is insufficient as the acceptance test.** Errors cancel,
   rounding hides them, and a matching total can coexist with wrong dropped IDs.
   Use the fuller suite: per-group totals, dropped-ID comparison, What-If probes
   that force a drop switch.
7. **The objective function was wrong.** `maximize grade/hours` prefers 50% in one
   hour to 90% in twenty. Correct form:
   `minimize hours subject to grade >= target + buffer`. Fix this in CLAUDE.md —
   it is the framing everything else inherits.

**MODERATE**

8. **Defer the Pareto-frontier planner.** The non-additivity problem is real —
   per-item swings double-count, because skipping one item stops another from
   being droppable — but group-wise frontiers with cross-product joins is a large
   build. For now: compute per-item swings, print the baseline, and **refuse to
   emit any multi-item skip plan**. Honest single-item advice beats a silently
   wrong plan. Build the frontier only if you actually want to skip two things in
   one group.
9. **Triage the missing-fields list.** Blocking, because they are silently wrong:
   `excused`, zero-point extra credit, the >100% weight rule, numeric ID
   normalization for `never_drop`, Canvas's retain-at-least-one behavior. Can
   wait: posted-vs-unposted, pending review, visibility.
   **Weighted grading periods are the dangerous one** — if YU uses them and they
   are unimplemented, the tool must refuse to emit any verdict rather than guess.

**THE BEST IDEA IN THE REVIEW**

10. **Shadow mode.** Run the simulator all semester, record every prediction, act
    on none of them, and compare against Canvas once grades post. Make it a hard
    gate: **no SKIP verdict is shown until shadow mode has been clean for three
    weeks.** This is how you get confidence without betting a grade.

## Code that is wrong right now

- `tests/test_leverage.py` — `_item()` passes `weight=`, which `LeverageItem` no
  longer has. Raises `TypeError`. Introduced when the dataclass was rewritten and
  the helper was not updated. **Fixed in this commit**, but the suite is still
  not a gate: the only drop test is an unconditional `xfail`.
- `src/coast/leverage.py` — the module docstring describes drop handling
  and weight renormalization incorrectly, and `ScoredItem.counts` excludes
  zero-point items. Marked inline with `KNOWN WRONG`. Do not build on it until
  the simulator is rewritten against `docs/codex-review-response.md` §1.

## Recommended sequencing — read this before picking a task

The leverage engine grew from "a weekend feature" into the whole project. The
calendar fill, deadline extraction, and weekly notes pipeline are simple, safe,
and return real hours with none of this risk.

**Ship the safe features first. Build the simulator slowly beside them, in
shadow.** The objective is fewer hours on school at the same grade; a wrong SKIP
costs exactly the thing the tool exists to protect, and there is no rush that
justifies that risk.

Suggested order:

1. Canvas client smoke test against the live API (`python -m coast.canvas_client`)
2. Syllabus extraction → dates, weights, policies
3. Calendar fill: class blocks (entered by hand — meeting times are not in the API)
   and every extracted deadline
4. Weekly notes sweep
5. Simulator, in shadow, with the full acceptance suite
6. SKIP verdicts — only after three clean shadow weeks

## Context that only lived in the conversation

- The tool is for Ari personally: first-year CS at Yeshiva University, running
  QuickBill, wants school to cost less time. Hours saved go to the business.
- He briefly wanted to sell this. The Canvas API Policy finding closed the
  fast path. Any revival starts from OAuth developer keys per institution, or
  selling to the institution, not around it.
- The guard in CLAUDE.md about not writing a `users` table is deliberate: the
  failure mode for this project is it quietly becoming a second startup and
  costing more time than it saves.
