---
title: "First two extractions, and what they say about the engine"
date: 2026-08-27
status: accepted
owner: Ari
---


| course | components | AI mode |
|---|---|---|
| MAT-1412 Calculus 1 | Midterm 35 / Final 50 / Attendance+participation 15 | **ASSIST** |
| COM-1320 Data Structures | Project 55 / Midterm 20 / Final 25 | **CHECK** |

Both sum to exactly 100 and carry a sourced quote. Three findings matter more
than the numbers:

1. **MAT-1412 collects no homework at all.** "Homework will be assigned in each
   class, but will not be collected." 100% of the grade is two exams plus
   attendance. There is no low-leverage busywork to skip — the engine has
   nothing to recommend against in this course, which is the correct answer, not
   an empty one.
2. **COM-1320's attendance rule is not a weighted component and does not fit
   this model.** Every unexcused absence costs one point off the final exam, and
   every third additionally drops the course grade by two letter places. Modeling
   attendance as 0% weight would tell me class is free to skip when it is one of
   the most expensive actions available. Recorded in `attendance_policy` and
   `notes`; the engine must not infer weight from absence of weight.
3. **COM-1320 is CHECK mode** on an unusually explicit quote, and late work
   there is zero credit rather than discounted — a missed deadline is
   unrecoverable, not cheap.
