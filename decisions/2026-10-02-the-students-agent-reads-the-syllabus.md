---
title: "The student's agent reads the syllabus, and the reading is theirs alone"
date: 2026-10-02
status: accepted
owner: Ari
---

# The student's agent reads the syllabus

Ari, 2026-10-02: "go with coast_write for the syllabus", approving step 4 of
the plan to put no model key on the server
(`00-inbox/2026-10-02-no-model-key-on-the-server-plan.md`), slice S3. Builds
on [A syllabus is read per student](2026-10-02-a-syllabus-is-read-per-student.md).

**Decision.**

- **A `syllabus` item is staged for the agent.** One per course and text,
  when the night finds a syllabus the student's agent has not read: the
  text, the rules the server's own reader is given (`extraction.PROMPT`) and
  the shape to answer in. Not on the dashboard: it is answered with a
  reading, not written.
- **The agent answers through `coast_write`, `what: "syllabus_extract"`.**
  No new tool. Coast validates the `SyllabusExtract` and runs the checks
  that need no model. A policy sentence that is not in the syllabus is
  refused, with the reason, so the agent reads it again: at night the same
  rule quietly resets the mode, but an agent can be asked. A weight or a
  date code cannot place is a flag kept with the reading, not a refusal.
- **The reading is that student's alone, in a table of its own.** It is a
  row in `student_readings` (migration 0076), private like every table that
  names a student, and the student's enrolment points to it. This changes
  one detail of [A syllabus is read per student](2026-10-02-a-syllabus-is-read-per-student.md):
  `enrolments.extract_id` pointed at the pooled `course_extracts`; it now
  points at `student_readings`. `course_extracts` stays pooled and carries
  no student, as the schema tests require. A first cut put a `student_id`
  on it and those tests refused it.
- **Every reader joins the reading through one fragment**,
  `extraction.READING`: the student's own row if their enrolment names one,
  else the section's. Row-level security does the rest: another student's
  query cannot see the row at all.
- **The syllabus's text travels with the reading** (`material_id`), because
  a teacher's address is matched against that text.
- **Nothing is overwritten, so it can be undone.** Each reading names the
  one it took over from (`replaced`). `coast_write`, `what:
  "syllabus_undo"`, puts the course back on exactly that one: the student's
  own earlier reading, or the section's. It never lands on a reading the
  student had already left (a first cut took "the newest older one", which
  after read, read, undo, read, undo is the one just undone; caught in
  review). Settings says when the reading in use is the agent's, the day it
  was read, and that it can be put back. This is what keeps a reading
  inside `coast_write`'s rule.
- **The text a reading is checked against is Coast's own**, from the item's
  brief. The agent sends the item's id and the reading, never the syllabus.
- **Reading a syllabus is work done.** The call log counts it, and
  `submit_handed_notes` with it, so an agent that did only that is not
  reported as having connected and written nothing.

**The Settings line shows the day the reading was made**, not the day the
student moved to it after putting one back. Ari, 2026-10-02, asked whether it
should show both: "leave it as built" (said in the session that built the
per-student reading, and relayed from there).

**Not changed.** The server still reads each syllabus for the section at
night, on Coast's own model account, and that reading stays the fallback
for a student whose agent has not read theirs. Removing it is the next
slice.

**Cost.** Each student's plan pays for reading their own syllabi. A weight
put on the wrong component is not caught by code: the checks confirm the
number is in the text, not what it belongs to. `syllabus_extract` runs 7
queries and `syllabus_undo` 9, pinned.
