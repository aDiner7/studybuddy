---
title: "Syllabus sweep across all 16 courses: 6 readable, 5 extracted"
date: 2026-08-27
status: accepted
owner: Ari
---


Ran the finder over every enrolled course, not just the recent terms.

| course | term | source | weights | AI mode |
|---|---|---|---|---|
| MAT-1412 Calculus 1 | Sp'26 | `Syllabus for MAT 1412.pdf` | 35/50/15 | ASSIST |
| COM-1320 Data Structures | Sp'26 | intro deck | 55/20/25 | CHECK |
| **POL-2290 Israeli-Palestinian** | F'25 | `syllabus.pdf` | **25/15/60** | UNKNOWN |
| MAT-1160 Pre-Calculus | F'25 | `PRECALCULUS_SYLLABUS_FALL_2025.pdf` | 40/30/25/5 | CHECK |
| COM-1300 Intro to CS | F'25 | course overview deck | 54/14/14/14/4 | CHECK |
| COM-1310 Math for CS | Sp'26 | 49 files, none a syllabus | — | — |

All five sum to exactly 100.

**The validation that matters.** POL-2290 is the only course with
`apply_assignment_group_weights=True`, and its syllabus weights match Canvas's
live assignment-group weights **exactly** — Participation 25.0, Midterm 15.0,
Final 60.0. That is the first and so far only cross-check of extraction against
ground truth, and it passed. It is stronger evidence than it looks: the syllabus
header says "Academic year 2019-2020", so a recycled document still agreed with
the live gradebook.

**POL-2290 states no AI policy at all** → `UNKNOWN`, correctly flagged by
`review_flags()`. Decision #4 reads UNKNOWN as CHECK, and that inference must
stay visible rather than being quietly promoted to a mode. Pinned by a test.

**The C.S. attendance rule is department-wide**, not per-instructor — COM-1300
and COM-1320 carry identical wording ("Throughout the C.S. Department"). One
point off the final exam per unexcused absence, plus a two-letter-place course
drop every third. It applies to any YC CS course.

**MAT-1160 is the first course with real skippable-work leverage:** homework is
40% of the grade *and* actually collected. Every other extracted course is
exams-plus-attendance, where there is nothing to skip.
