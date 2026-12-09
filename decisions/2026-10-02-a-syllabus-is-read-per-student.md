---
title: "A syllabus is read per student; the section's reading is the fallback"
date: 2026-10-02
status: accepted
owner: Ari
---

# A syllabus is read per student

Ari, 2026-10-02, approving step 4 of the less-server-code plan
(`00-inbox/2026-10-02-no-model-key-on-the-server-plan.md`), and earlier the
same day: a syllabus is read per student, not shared by a section.

Amends [Syllabus extraction runs on the server on Ari's key](2026-09-07-syllabus-extraction-runs-on-the-server-on-aris-key.md):
the pooled reading it describes stays, as the fallback.

**Context.** A course had one reading, `courses.current_extract_id`, and
every student in the section shared it. Step 4 has each student's own agent
read their syllabus, and one student's agent must never change what another
student sees. The pooled column was read in 24 places across 15 modules.

**Decision.**

- A student's own reading hangs off their enrolment: `enrolments.extract_id`
  (migration 0075), nullable, pointing at a `course_extracts` row.
- Which reading applies is answered in one place, in `extraction.py`:
  `READING_ID`, the SQL every query joins on (the student's own, else the
  section's pooled one), and `extract_for(engine, student, course)` for one
  course. `POOLED_ID` is the section's alone, for a script with no student.
- No other module names `current_extract_id`. A test pins where the name
  occurs (`tests/server/test_reading_per_student.py`): the resolver and the
  three statements that store a pooled reading.

**Not changed.** Nothing sets `enrolments.extract_id` yet, so every student
still sees the pooled reading. The server's own extraction and the writes
that store a pooled reading are as they were. Query counts are unchanged:
the resolver is an expression inside queries that already ran.

**Cost.** Two queries (`tools.list_work`, `weekly._notes_in`) gained a join
on the student's enrolment to have something to resolve against. The five
"this course has no reading" checks now ask whether any reading applies to
the student, which is the same question until a student has their own.

**Next.** The agent's reading, the refusal of a policy quote that is not in
the syllabus, undo, and the Settings line are the next slice of the plan.
