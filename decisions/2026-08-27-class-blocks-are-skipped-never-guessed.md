---
title: "Class blocks are skipped, never guessed"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** `class_events()` returns `[]` for any meeting block missing clock
times or term bounds, and `review_flags()` names exactly what is missing.

**Why:** a block on an invented hour is worse than no block. It gets trusted, and
it is silently wrong every week for a semester — the same failure shape as a
wrong SKIP verdict, in a feature that was supposed to be the safe one.

**What this produces today:**

| course | outcome |
|---|---|
| MAT-1160 | ✅ `Tue/Thu 15:00–16:15 @ Furst Hall F215`, recurring |
| MAT-1412 | ⛔ days known (Mon/Wed lecture, Fri recitation), **no clock times** |
| COM-1300 / COM-1320 / POL-2290 | ⛔ no meeting times in the syllabus |

**A real bug this caught:** the first occurrence must be the first date on or
after `term_start` that the class actually meets. A Tue/Thu class in a term
starting Wednesday would otherwise emit its first block on that Wednesday — a
meeting that does not exist. Pinned by
`test_first_occurrence_skips_forward_when_term_starts_off_cycle`.

**Known wrong, recorded not hidden:** MAT-1160's `term_end` is `2026-01-01`,
taken verbatim from the syllabus's "Duration: August 26th, 2025 – January 1st,
2026". That is the registrar's enrollment span, not the last day of class, so the
recurrence runs past the real end of the semester. Recorded as stated rather than
invented; correct it by hand when the true last class day is known.
