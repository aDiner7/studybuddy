---
title: "Canvas wins a deadline the syllabus also has"
date: 2026-09-03
status: accepted
owner: Ari
---

**Decision.** The study planner merges syllabus `key_dates` and Canvas
assignments on `(course, date)`. Where both carry the same day, the Canvas
row is planned and the syllabus row is dropped; a weight the syllabus knew
is carried onto the Canvas row when Canvas matched no grade component. A
syllabus date Canvas has not posted is kept. Two Canvas rows on one day are
two assignments. `merge_assessments()` in `coast/study.py`.

**Why.** FYWR-1020's syllabus was extracted the same evening its Canvas
page went live. The planner listed "Personal Narrative Essay -- first draft
due" from the syllabus and "The Personal Narrative Essay (first draft)"
from Canvas as two assessments on 13 October, and would have planned
twice the study time for one essay. Ari, 2026-09-03: remove the duplicates,
and make it automatic.

**Why not delete the key_dates from the extract.** They are the fallback:
Canvas posts assignments a few weeks ahead, and the syllabus is the only
dated source for the rest of the term. Deleting them by hand would also
have to be redone every time Canvas posted another one.

**On a dropped course.** Nothing new was needed: `roster_sync.py` archives
the extract, the planner reads live extracts only, Canvas stops serving the
course's assignments, and the scheduled `study_plan.py --write` prunes the
course's future study blocks as blocks no longer in the plan.

**Cost.** A syllabus date and a Canvas assignment that genuinely differ but
fall on the same day in the same course are planned as one. That is the
right default for a writing class with one deadline per class day; a course
with an exam and a separate project due the same day would need both in
Canvas to be planned as two.
