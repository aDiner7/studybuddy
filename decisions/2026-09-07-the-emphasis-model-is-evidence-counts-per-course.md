---
title: The professor-emphasis model is evidence counts per course, shown in the briefs
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, late on 2026-09-07: build the build spec's feature 9 now. It is not
a return of the leverage engine removed on 2026-09-02: nothing here ranks
assignments, labels work, or predicts a grade.

**What it is.** For each course, a topic vocabulary taken from the
headings of the notes the student's own Claude wrote, and for each topic
a count of where the course itself returns to it: in how many recorded
lectures, on how many slide decks, in how many homework prompts, and in
how many syllabus key dates. The counts are stored per course (pooled:
they describe the course) with the date they were computed, and the top
topics go into every notes and mock-exam brief as an "Emphasis" section
with the counts beside them, so the student's Claude weights its
questions toward what the room kept hearing and the student can see why.

**What it is not.** No hidden score. Every number in the section is a
count the student could reproduce from the same files. Announcements are
not counted until ingest stores them.

**Cost.** A topic the notes never named is never counted; the model is
only as good as the headings. That is the intended dependence: it grows
with the notes, and it never invents a topic.
