---
title: "Mock exams are staged from stated coverage, never assumed"
date: 2026-09-02
status: accepted
owner: Ari
---

**Requested:** before each midterm and final, work out whether it is
cumulative and which lectures it includes (transcribed lectures too), and
produce three mock papers -- easy, moderate, hard -- with solutions, built
from the notes it covers.

**Split the same way as lecture notes.** Detection and staging are
automated (`src/coast/exams.py`, `scripts/exam_prep.py`, sweep stage 6b);
the papers are written in-session by the scheduled task (step 3b of
`canvas-homework-draft`) and registered by `scripts/add_exam.py`. Same
reason as before: unattended generation needs an API key this project does
not have, and the sweep already hands a session its inputs.

**Coverage is a fact, never a guess.** `KeyDate` gained `cumulative`,
`covers` and `coverage_quote`. The task fills them from what the syllabus,
the Canvas exam page, or the professor in a transcript actually SAID, quoting
the sentence. When nothing says, all three stay empty, the window is the
conservative one -- everything since the previous exam in that course --
and the brief and every paper open with "NOT STATED, assumed". A final is
not assumed cumulative. Rejected alternative: default finals to cumulative.
It is usually true and it is exactly the kind of usually-true that doubles
an evening's revision when it is not.

**Chapters beat dates.** ECO-1010 posted every chapter on day one, so by
posting date every note sits in week one and a date window sees all or
nothing. A coverage statement naming chapters filters notes by the chapter
in their title instead; notes that name no chapter, and transcripts, still
go by date. This is why every chapter has its own note
([decision](2026-09-02-every-chapter-is-its-own-doc.md)): the filter has
something to match.

**Fourteen days out.** Matches the study planner's furthest session, so the
first revision evening has the papers waiting.

**Re-staged when the sources change.** The brief carries a fingerprint of
its source set. A lecture recorded inside the window after the papers were
written changes it; the brief is rewritten and the registry entry marked
stale, the board says "new material since these were written", and the next
session redoes the papers. Not re-staged on a syllabus change alone.

**Solutions are enforced, not requested.** `add_exam.py` refuses a paper
with any unanswered question. The requirement was "with solutions"; a
prompt line is advice, the exit code is the rule.

**What is not done.** A TBD exam (POL-1301's final) stages nothing until it
has a date, consistent with the planner. Nothing here reads Canvas quizzes
as exams: the syllabus extract is the source of exam dates, as it is for
the study plan.
