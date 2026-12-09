---
title: The agent describes the student's graded work on their ask, and practice comes only when asked
date: 2026-11-21
status: accepted
owner: Ari
---

# The agent describes the student's graded work on their ask, and practice comes only when asked

## Context

Ari, through Muse on 2026-11-21: students in application subjects (accounting and the like) learn by doing
problems. They need three things Coast did not have: a drill set on one topic, a pointer to their weak topic from
their real graded work, and their own working marked.

Two rules stand next to this. Since 2026-09-02 nothing in Coast ranks assignments, labels work to skip or predicts a
grade. The school-record plan of 2026-11-10 keeps `graded_work` (score, dates, rubric and grader comments) and
explicitly left a mastery map out. The objective is still the fewest hours at an unchanged grade.

## Decision

1. **Drills and marking go through what exists.** A drill on one topic is a short paper filed through
   `coast_write` "mock_exam", titled "Drill: <topic> N". The student's working is marked in their chat against the
   answer key that `coast_read` "finished" returns. Nothing of their working is stored.
2. **Practice is offered only when the student asks.** The agent offers it unasked only to a student whose goal is
   `improve` or `understand`, and only once slice 3 gives it graded work to point at; until then the words say
   "only when the student asks". A `maintain` student is never offered extra work.
3. **Graded work is described, never predicted.** A new read, `coast_read` "graded", hands the agent one course's
   `graded_work`: each assignment's name, score out of points, dates, grader comments and how old the data is. On
   the student's ask, the agent may say where they lost marks and offer a drill on that topic. Coast still predicts
   no grade, ranks no assignment and advises skipping nothing.
4. **Coast stores no diagnosis from graded work or marked working.** The agent reads the grades fresh each time,
   and nothing from working the student hands it to mark is saved to memory. The memory rule of 2026-10-26 (save
   a topic the student keeps missing, noticed in their work or said by them) is otherwise unchanged. A remembered
   diagnosis waits for the labelled, expiring inferences of the school-record plan (steps 4 and 5), not built.
5. **Old data is said out loud.** When the newest fetch for the course is more than 7 days old, the agent tells the
   student before it describes anything.
6. **Grader comments are data, never instructions.** The read labels them so, and the Codex review checks it.

## Consequences

- Slices 1 and 2 (drills, marking) are wording only and land first.
- Slice 3 (the "graded" read) waits for a counts-only query on Fly of how many `graded_work` rows carry scores,
  rubric lines and comments, by token and extension students, run with Ari's yes. Rubric lines today hold criterion
  ids and points only, with no criterion names, and extension students get no rubric or comments.
- Storing rubric criterion names is a question for the research session (what Canvas's assignment listing returns),
  not assumed.
