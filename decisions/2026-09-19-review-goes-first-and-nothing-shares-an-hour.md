---
title: Review goes first, and nothing in the calendar shares an hour
date: 2026-09-19
status: accepted
owner: Ari
---

## What was wrong

Coast suggested two things at the same time. Three separate causes, all the
same shape: each placer decided an hour on its own and told no one.

1. **Review on top of study.** `srs.review_events` pinned its fifteen-minute
   block to the study window's opening hour. `study.deconflict` laid study
   blocks end to end but never saw the review block. Every evening with a due
   card and a coming assessment showed both at 20:00. Deterministic, not
   intermittent.
2. **The planner read a different timetable from the feed.** Since
   2026-09-16 class blocks come from the registrar timetable the connector
   submits, with the extract as fallback (`feed._scheduled`). The study
   planner still built its busy list from the extract alone, so a course with
   a timetable and no syllabus was invisible to it.
3. **A weekly class blocked one day of the term.** `class_events` returns one
   event per meeting block carrying an RRULE. `study.free_from` compared
   against `.start`/`.end` literally, so a Monday/Wednesday lecture was busy on
   the term's first Wednesday and free every week after. This is the root one:
   fixing (2) alone changes nothing.

## What was decided

**Order is review, then study, behind whatever is already there.** Fifteen
minutes of recall belongs at the fresh end of the window, not the tired end.
The cost is that on a review night the study block starts fifteen minutes
later and the tail of a crowded evening runs nearer `latest`.

A study block that no longer fits is dropped and counted by
`dropped_for_space`. A review block that does not fit is dropped and counted
too, by `srs.dropped_reviews`, and `review_events` returns the days it missed
alongside the blocks it placed. This was the one thing the first draft of
this decision got wrong: it claimed review drops were counted "as they
already were", and they were not counted at all.

It matters because the drop is routine, not exceptional. Under the default
preferences (no study on Shabbat, window opening at 20:00) candle lighting is
before 20:00 all year, so a Shabbat-observant student on the evening window
loses the Friday review block EVERY week. That is the right answer -- they
are not studying -- and it is better than the old behaviour, which planted
the block on Shabbat. But unexplained it reads as the feed being broken, so
the Review page now says plainly that today has no calendar block and why,
and that the cards are still there.

The count goes through `feed.review_gaps`, which shares `feed._assemble` with
the feed itself rather than re-deriving where a block would land. Two readers
of one question is what put two blocks on one hour to begin with.

Pressing the evening against `latest` exposed a bug older than this change:
`latest` bounded a block's START and not its END, so a two-hour block pushed
to 22:30 was placed 22:30-00:30, filed under the previous day, and the search
then ran on into the small hours with `begins.hour` back at 0. Class blocks
only became genuinely busy with this change, so this was reachable for the
first time. `free_from` now refuses a block that cannot finish before
midnight and `deconflict` compares datetimes rather than hours.

**Class blocks are expanded before anyone asks whether an hour is free.**
`calendar_sync.occurrences` expands our own rule shape
(`FREQ=WEEKLY;BYDAY=..;UNTIL=..`) into concrete blocks; a rule in any other
shape is passed through unexpanded rather than guessed at. `study.plan` and
`study.deconflict` expand their own `busy` on entry, so no caller can forget
-- the local build and the dashboard are fixed without touching either.

**One schedule resolver.** `feed._scheduled` moved to
`study_blocks.scheduled`, and the planner resolves each course the same way
the feed draws it. The review block is searched for with the planner's own
`free_from`, so it dodges classes and Shabbat by the same rules.

## What is now guaranteed

No two timed events in the feed overlap. Pinned by
`test_nothing_in_the_feed_shares_an_hour_with_anything_else`, and each of the
three causes has its own regression test that fails without its fix.
