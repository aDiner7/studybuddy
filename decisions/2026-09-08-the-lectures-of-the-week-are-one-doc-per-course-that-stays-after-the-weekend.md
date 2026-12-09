---
title: The lectures of the week are one Doc per course, listed on Review, kept after the weekend
date: 2026-09-08
status: accepted
owner: Ari
---

Ari, 2026-09-08: on the Review page, per class, that week's lecture notes
accumulate into a "Lectures of the week" Doc, which appears in the review
queue and is permanent. Built on both surfaces: the local artifact build
he still uses, and the hosted product.

**The shape.** A middle layer between the chapter and the term. Every
chapter a course taught in one week (its notes' Monday, the bucket the
weekend review already uses) is stitched, in the order taught, into one
document per course per week. The chapters stay their own Docs (decision
2026-09-02) and the term Doc stays; this is an accumulation, not a fold.

On the Review tab each class shows one row: the newest week taught, its
chapters listed, its Doc linked once uploaded, and earlier weeks behind a
"Past weeks" control. Nothing is cleared on Monday. The review stays
stateless: the rows are a pure function of the notes on disk and today.
A week that has not started is not listed; readings dated months ahead are
staged, not taught.

Mid-week the document is partial and is rebuilt at every sweep, so on
Wednesday it holds Monday and Tuesday. The upload replaces the same Drive
file, in the course's Lectures folder, so the link never changes. The link
is recorded in `data/week-docs.json`, keyed by course and Monday, not in a
note's frontmatter: a week Doc belongs to several notes.

**Hosted.** The same document is composed on request from the latest notes
submissions at `/week/<code>/<monday>` (page, PDF, DOCX, text); nothing is
stored and nothing goes stale. A note's week is the Monday of the day its
first version was written, by the timestamp's own date, and the weekend
review now uses the same rule (Codex review, same day: bucketing the
latest version by campus time moved an edited chapter into the week of
the edit, and dropped an imported Monday-midnight note into the Sunday
before). The Now tab and the review page carry the
same per-course list. The week Doc is not yet mirrored to Google: the
mirror walks submission rows, and a composed document has none. A follow-up
if the cohort wants it in Drive.

**Cost.** One more upload per course per week at every sweep, and a list on
Review that grows all term, which is why past weeks collapse.
