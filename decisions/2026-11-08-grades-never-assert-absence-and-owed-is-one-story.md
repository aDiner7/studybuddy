---
title: Grades never assert absence, and owed is one story
date: 2026-11-08
status: accepted
owner: Ari
---

Source: the manual Coast test Ari directed on 2026-11-08
(`~/workspace/coast-manual-test/GOOD-BAD-UGLY.md`, spec items 1 and 3).
Walking Canvas by hand showed get_grades saying POL-1101 "no score yet"
a week after its Exam 1 was graded 47/50, and ECO "no score yet / Canvas
has no current score" with nine graded items in Canvas — while
list_work returned an empty queue in the same minutes that get_today
showed the FYWR essay owed with a draft staged.

**Diagnosis.** Ingest was never the gap: assignments are fetched with
`include[]=submission` and snapshotted whole, so every item score Coast
could need was already stored. The status card read exactly one field —
the enrolment's `computed_current_score`, which Canvas fills only when
the course publishes a current total — and rendered its absence as a
claim about Canvas. The owed divergence was two code paths: Today's
owed list is built from the calendar plus every work item, while
list_work read only `queued`/`claimed` work items, so filing a draft
(status `done`) removed the item from the queue while the student still
owed the assignment.

**Decision.**

- A course with graded items in the snapshot never renders "no score
  yet". When Canvas publishes no overall, `status_card` computes the
  figure from the graded items by Canvas's own algorithm
  (`coast.grading.course_score` over the course's snapshotted
  assignment groups, weights and drop rules), and the row labels it as
  Coast's figure from the graded items and lists the items. When no
  figure can be computed, the row says items are graded and no overall
  is published.
- The term GPA counts Canvas's published scores only; an item-computed
  figure is shown, never counted, and its row says why.
- A course with nothing graded carries its last sync
  (`canvas_snapshots.fetched_at`, already stored since 0001 — no
  migration): "no score recorded — last synced …", so the absence is
  Coast's staleness, not a claim about Canvas.
- Owed-ness has one predicate, `dashboard.handed_in`, read by both
  Today's owed list and list_work. list_work's queue statement gains a
  UNION branch — done homework with a filed draft, not handed in, not
  past due — marked `draft: true` in the same statement, so the queue's
  pinned query count does not move. Drafted rows are finished work: a
  share never offers them.
