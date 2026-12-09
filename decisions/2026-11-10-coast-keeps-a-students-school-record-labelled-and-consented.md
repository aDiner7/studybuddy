---
title: Coast keeps a student's school record, labelled and consented
date: 2026-11-10
status: accepted
owner: Ari
---

# Coast keeps a student's school record, labelled and consented

## Context

Ari, 2026-11-10, brought Muse's memo on what Coast should store to become a moat: structured, longitudinal,
outcome-labelled history of a student's school life that no general agent holds. Ari's answer to "that is aimed at a
bigger company" was that Coast means to become one. History cannot be collected after the fact, so the capture that
only pays at scale has to start while Coast is small.

What Coast holds today (origin/master at e033524):

- **The pooled layer already exists.** Migration 0001, "written for the moat", keys `universities`, `terms`,
  `courses`, `course_materials` and `course_extracts` per university and course, shared across classmates. Keying
  course data for later pooling is done.
- **Graded work is held only as a live mirror.** `ingest.py` fetches the current term's assignments with
  `include[]=submission`, so `submitted_at`, `score` and `workflow_state` arrive, and writes them to
  `canvas_snapshots`, upserted in place on `(student_id, endpoint, canvas_id)` and pruned by `_reconcile` to what the
  last fetch returned. Nothing is kept as a record of its own, past terms are never fetched, and neither rubric scores
  nor the instructor's comments are fetched at all.
- **Memory cannot tell a fact from a guess.** `student_memory` (0149) has `kind in (fact, preference, goal,
  constraint)` and no confidence or expiry; since 0150 an agent's line is used at once. An agent's guess about the
  student becomes a permanent fact read by every `whoami`.
- **There is no record of consent to share anything.** No table says what a student agreed to share, with whom, or
  when.

## Decision

1. **Each student's graded work is a record of its own, kept while the account lives.** One private row per
   assignment the student has a submission for: course, assignment, `due_at`, `submitted_at`, `graded_at`, score,
   points possible, rubric scores per criterion, and the instructor's comments. It is facts copied from Canvas, never
   an inference. A later fetch updates a row; a course leaving the current term never deletes it. The account's
   deletion takes it, the export carries it, and it is private like every table that names a student. Past terms are
   fetched once, for every course the student's token can still read, because Canvas can stop showing a concluded
   course and what is not kept by then is gone. That needs a listing of its own: `all_enrolled_courses()` asks only
   for active enrolments, so a concluded enrolment never appears in it. A class the student hid
   (`enrolments.dropped`, decision 2026-10-13) is never fetched for the record, now or in the backfill; rows already
   kept for it stay. Rubric scores and comments are facts or are unknown: where a sync cannot fetch them (the Chrome
   extension today), the row says so rather than storing them as empty, and never overwrites what an earlier fetch
   kept. Instructor comments reach an agent, when they do, as data, never instructions.
2. **A guess is labelled a guess, and it expires.** `student_memory` gains `inference` as a kind, a `confidence`
   (`low`, `medium`, `high`) and an `expires_at`. An inference must carry a confidence and an `expires_at` no more
   than 90 days after the row's `updated_at`; every other kind carries neither. The database enforces both, not only
   the code. Filing the same line again renews it and may change its kind, confidence and expiry, except that an agent
   never turns a line the student wrote on `/memory` into a guess. A line the student writes, edits or keeps there is
   theirs: it becomes a fact with no expiry, even when it matches a line an agent filed. Both `whoami` doors (school and careers) leave out
   expired lines and hand an inference over as a guess with its date. An expired line is deleted the next time a line
   is saved, so it never counts against the 50. Lines kept before this decision stay as they are: which of them were
   guesses cannot be told now. The student sees and deletes them on `/memory` as before, and an agent that files one
   again as an inference converts it.
3. **What a student agreed to share is recorded per scope, and nothing derived from a student is shared without
   it.** What describes a course rather than a student (syllabus, posted material, extracts) stays pooled with the
   section under the consent given at sign-up, as the privacy policy and terms already say; this decision does not
   change that. A private `student_consents` table: scope, granted at, withdrawn at, and the version of the words the
   student agreed to. Three scopes are named now: `pool_course` (patterns drawn from students' own work, such as how a
   class's rubric scores fall, shown anonymised to classmates), `context_api`
   (a named outside app reads the student's Coast context) and `employer` (one named employer sees evidenced work).
   No scope is granted by default and this decision builds no feature that uses one. Each such feature is its own
   later decision, and it asks the student when it ships.
4. **Two things Coast never keeps or sells, at any size.** Coast never stores a comparison of what its agent drafted
   with what the student submitted: that is a record of how much of a submission an AI wrote, held against the student
   it was written for (decision 2026-10-13: the student, not Coast, answers for the course's AI rule). Coast never
   sells a student's data, raw or per student, and never sells analytics about its students to their institution.
5. **Every new field names what it improves.** A field enters a record only with the agent answer that gets worse
   without it, written in the decision or plan that adds it.

## Not decided here

The concept-level mastery map, the log of each run and nudge with what the student did with it, and the pooled
professor model are each a later decision. The professor model's network effect needs many students in the same
sections, which argues for winning one campus densely; that is a go-to-market question, not a schema one.

## Consequences

- One more Canvas endpoint per course per sync (one or more pages), for submissions with rubric assessments and
  comments. Its call and page counts are pinned in the ingest tests and its SQL writes counted there; `test_perf.py`
  counts SQL per route and tool and has no ingest ceiling. Which Canvas routes return rubric scores and comments for
  the student's own token, and list concluded enrolments, is a web question for the research session, settled before
  code.
- Students synced through the Chrome extension get a record from the submission fields its assignments already carry,
  with rubric and comments marked unknown, until the extension sends them.
- Instructor comments are free text about the student's own work. They are held as private as the work itself and
  are never pooled under this decision.
- The memo's monetisation paths (context API, employer matching) become possible later without asking every existing
  student again for history that was never kept.
