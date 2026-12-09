---
title: "The GPA card starts from Banner's own figure, read by the agent"
date: 2026-09-05
status: accepted
owner: Ari
---

**Extends** the 2026-09-03 GPA-card decision, whose `prior_gpa` and
`prior_credits` were typed by hand into `data/gpa.json` because "Canvas does
not expose it". Banner does.

**Finding.** InsideTrack -> Students -> View My Grades is a Banner Page
Builder page whose grid is fed by a JSON endpoint on the same host,
`BannerExtensibility/internalPb/virtualDomains.yu_ViewGrade_CourseWork`,
with `keyterm=[All]` and `keylevel=-All-` returning one row per course ever
taken: term, level, code, section, CRN, title, midterm grade, final grade,
credit hours, earned hours, GPA hours, quality points. It answers a plain
fetch from that page in the student's signed-in session.

**What the hand-typed number was worth.** `gpa.json` said 3.6 over 15
credits. Banner's rows give 184.833 quality points over 60 GPA hours, 3.081,
across 17 graded courses in four terms. Undergraduate rows alone are 2.689
over 30 hours; Torah-studies rows alone 3.472 over 30. The card had been
computing "what each class needs" from a starting point that does not exist.

**Decision.**
1. The agent fetches that JSON in the student's browser session during
   onboarding and saves it to `data/cache/registrar/grades.json`;
   `scripts/grades_import.py` parses it (`src/coast/grades.py`), writes
   `data/grade-history.json`, and with `--apply` sets `prior_gpa` and
   `prior_credits` in `data/gpa.json`, with a `prior_source` line saying
   exactly what arithmetic produced them. Nothing else in `gpa.json` moves.
2. **The raw Banner figure is the prior**: every row with a final grade,
   Torah-studies rows at the GPA hours Banner assigns them, quality points
   over GPA hours. Ari chose this on 2026-09-05 over the one-unit
   morning-session reading recorded in `data/course-credits.json`. That
   reading still governs how the *current* term's morning courses fold
   into one unit on the card; the two are different questions (how the
   past was scored versus how this term is weighted) and the decision does
   not reconcile them. If Banner turns out to score the morning session as
   one unit after all, the current-term rule changes, not this one.
3. Rows with no final grade are the term in progress. They stay in the
   history with their midterm grade and are excluded from the prior. That
   midterm column is the first real mid-semester signal the tool has per
   course; using it is a later decision.
4. Refusals: a payload that is not a list of Banner rows, a duplicate CRN
   within a term, a graded row whose GPA hours and quality points disagree,
   or a non-numeric hours field. No silent partial averages.

**Not decided.** Whether the dashboard should also show the official
cumulative from the emailed unofficial transcript as a cross-check; the
endpoint is Banner's own arithmetic so it should agree, but nobody has
compared them.
