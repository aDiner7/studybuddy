---
title: "Today reads the student's own Google Calendar"
date: 2026-09-16
status: accepted
owner: Ari
---

**student U's Zoom meeting was on his Google Calendar and not on the dashboard.**
He asked why, on 2026-09-16. The answer was that the hosted dashboard never
read a calendar: Google was connected write-only, the feed and the mirror
pushed Coast's classes, deadlines and study blocks out, and Today was built
from the registrar timetable, the syllabus and Canvas. The 2026-08-28
decision that "the dashboard reads Google Calendar live" was the local
artifact on Ari's Mac, never the hosted product.

**Now Today reads the primary calendar back.** `google_mirror.own_events`
lists the coming nine days with `singleEvents`, drops Coast's own blocks
(they carry the UID extended property) and all-day events, and returns
timed blocks in campus time with the place, or the meeting link when there
is only a link. `own_calendar` wraps it for the page: empty without a
grant, empty on any Google failure, held ten minutes per student so a page
load is not a token refresh and a list call every time. The rows sit in
Today's schedule in time order with the classes, uncoloured, with a
`Join` link for a Zoom or Meet; the headline stays the next class, and
these events never enter the feed, the mirror or `get_calendar`, so nothing
Coast read is ever written back.

**No new consent.** The `calendar.events` scope Coast already asks for
covers reading events on the student's calendars, so a connected student
sees the rows on the next load and nobody reconnects.

**What is deliberately out.** All-day events (a day, not a commitment),
secondary calendars, and a Week tab; the week still lives in Google
Calendar, where the student already sees both sides. A cache entry is
in-process, so a second machine would refresh on its own; there is one.
