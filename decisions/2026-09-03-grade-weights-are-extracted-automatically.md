---
title: "Grade weights come from the Canvas syllabus without Ari reading it"
date: 2026-09-03
status: accepted
owner: Ari
---

The GPA card scores each course on its syllabus's weight table, and that
table must arrive without Ari reading the syllabus. Automatic here means
what it means everywhere else in Coast: the scheduled 07:09 Claude session
does the reading, on the subscription, with no API key.

**The route.** `scripts/extract_weights.py --pending` runs in the sweep on
the days the roster or the Canvas watch found something new -- a syllabus
is read once, and a late-posted one arrives as a new file the watch sees; a
changed one arrives by email, which the mail watch already surfaces. It
lists every current course whose extract has no weights and where its
syllabus text is, fetching it from Canvas when it is not cached. The 07:09
session reads that list, writes `components` into the extract -- or runs
`--points CODE` when the syllabus adds points up, as POL-1101's does -- and
runs `--check`, which refuses a table that does not sum to 100. The same
split the notes, quizzes and Docs already use.

**The API route stays as an option.** With `ANTHROPIC_API_KEY` set, the plain
run does the reading itself through `messages.parse`, cached on the text's
hash, and writes validated weights. That is for a user who has a key rather
than a subscription; Ari chose the subscription route on 2026-09-03 after
seeing that nothing else in Coast holds a key.

**Relation to 2026-08-27.** *Syllabus extraction runs in-session, not through
the API* still holds. This decision only makes the components table a
standing item on the scheduled session's list rather than a once-per-course
chore, and adds the optional key path for other users. Meeting times, key
dates and policies are unchanged; a hand-written components table is never
overwritten by either route.

**What it refuses.** No percentage breakdown in the syllabus, or weights that
do not sum to 100 within a point: nothing is written and the reason is
printed. The card then shows Canvas's own score, labelled as the fallback.
A wrong weight table is a confident wrong grade with no sign of it.
