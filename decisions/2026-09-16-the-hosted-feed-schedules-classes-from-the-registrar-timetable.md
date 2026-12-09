---
title: The hosted feed schedules classes from the registrar timetable, not the syllabus alone
date: 2026-09-16
status: accepted
owner: Ari
---

**What happened.** student U asked why Coast never put his classes on his
calendar. Onboarding step 5 has the student's agent read the registrar's
Schedule Details page and call `submit_timetable`; the server stored that
timetable in `student_facts` and handed it back through `get_courses`, and
nothing else read it. The feed, the Google mirror and the dashboard's
Today and Classes tabs all built class blocks from the syllabus extract's
`meeting_times` alone, in `feed.events_for`. A course whose syllabus gives
no clock times, or that has no extract, had no class blocks anywhere, and
the timetable step changed nothing. Decision 2026-08-28 already says the
registrar, not the syllabus, is the authoritative schedule; the hosted
build had not honoured it.

**Decision.** `feed.events_for` schedules each course from the registrar
timetable when it covers that course, and from the extract's meeting times
otherwise. The timetable's blocks replace the extract's blocks, never
merge with them: two sources for one course would double every class. A
course with a timetable and no extract takes its term bounds from the
university's calendar file (`term_start` and `last_regular_class_day`), the
UTS day for a term whose name says Zman, so a Jewish-studies course stops
on 17 December and a general course on the 23rd. Everything downstream is
unchanged: the feed, the Google mirror, the dashboard tabs and the agent's
`get_calendar` all read the same events.

**What it costs.** The extract's `dates`, `first_day` and `last_day` are
dropped for a course the timetable covers, because the timetable model has
no such fields; the closed-days file and the swaps still apply through
`session_dates`. A syllabus that lists its exact class dates is rarer than
a registrar row, and the registrar wins by decision.

**Not done.** `submit_timetable` is still an agent-only door; the setup
page has no form for a student without an agent. The local build reads
the registrar through `registrar_import.py` and is unaffected.
