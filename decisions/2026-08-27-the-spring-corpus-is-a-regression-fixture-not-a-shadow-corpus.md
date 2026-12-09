---
title: "The spring corpus is a regression fixture, not a shadow corpus"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** capture the completed Spring 2026 / Zman Aviv terms (7 courses) as
a committed-by-script, gitignored ground-truth fixture — and **do not treat
passing it as evidence the simulator is correct.**

**What it proves:** naive `sum(earned)/sum(possible)` reproduces Canvas's
reported `current_score` on all 6 verifiable courses, max delta 0.0021pp
(rounding). The unweighted raw-points path is confirmed against real data.

**What it cannot prove — measured, not assumed.** Feature coverage across all
7 courses and 38 assignments:

| feature | occurrences |
|---|---|
| `drop_lowest` / `drop_highest` / `never_drop` | 0 |
| weighted groups | 0 |
| `excused` | 0 |
| zero-point (extra credit) | 0 |
| `omit_from_final_grade` | 0 |
| `not_graded` | 0 |
| null `points_possible` | 0 |

Every defect the codex review found lives in code this corpus never executes.
It is total-parity-only, which the review already established is insufficient.

**Cost / consequence:** shadow mode as designed in the handoff cannot start from
this data. Validating drop-rule subset selection needs either synthetic fixtures
derived from Canvas's `grade_calculator.rb`, or live What-If probes against a
course that actually has drop rules. Neither exists yet.

**Guard:** `tests/test_corpus_parity.py::test_corpus_is_trivial` asserts the
corpus contains no weights and no rules. If it ever fails, a course with real
grading complexity has arrived and the corpus can start doing real work.
