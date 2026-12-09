---
title: "Shadow mode started, and why silence does not count"
date: 2026-08-28
status: accepted
owner: Ari
---


Shadow mode now runs as stage 4 of the daily job: simulate every current course,
record what was predicted alongside what Canvas reports, **act on nothing**.
Observations append to `data/cache/shadow-log.jsonl` (gitignored — real grades),
one line per course per run, never rewritten, so the record of what was predicted
before an outcome was known stays intact.

**The trap this design exists to avoid.** Canvas currently holds zero
assignments and zero scores for all three current courses. A naive
implementation would bank three empty weeks and unlock SKIP having verified
nothing at all. So:

    A week is clean only if it contains at least one real comparison
    AND every comparison in it matched.

A **no-data week breaks the streak** rather than being skipped over. That is
deliberately harsher than "ignore empty weeks": the gate exists to accumulate
evidence, and silence is not evidence. Pinned by
`test_an_empty_week_breaks_the_streak_rather_than_extending_it`.

**Absence is not agreement.** An observation where Canvas reports nothing — a
course with no graded work, or one with `hide_final_grades` — is recorded but is
not a comparison. COM-1320's hidden total is never written into the log even
though the simulator can compute it; suppression has to be our deliberate choice.

**Tolerance is 0.05 percentage points**, because Canvas rounds what it displays
(the simulator's 63.5921 against Canvas's 63.59 is agreement, not drift).

**Running daily rather than weekly is stricter, not looser.** Seven observations
land in each week bucket, and a single mismatch on any day dirties the whole
week.

**First run, honestly reported:**

    shadow week 2026-08-24
      POL-1301   simulated=-  canvas=-  nothing graded yet -- no comparison
      JTH-1022   simulated=-  canvas=-  nothing graded yet -- no comparison
      PHY-1021   simulated=-  canvas=-  nothing graded yet -- no comparison
    this week: no-data
    clean weeks in a row: 0/3
    SKIP verdicts are still withheld.

**The clock has not started.** It cannot start until a professor posts a graded
assignment — which is exactly what the Canvas watch is waiting for. Three clean
weeks is therefore at minimum three weeks after the first grade appears, not
three weeks from today.
