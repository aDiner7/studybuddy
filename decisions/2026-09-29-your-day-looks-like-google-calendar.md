---
title: Your day looks like Google Calendar
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29, after the taste pass: "the calendar still looks bad, make
it look like google calendar". Your day now draws like Google Calendar's
day view.

- **Header:** the day's short name over its date, in a filled accent circle.
- **Gutter and grid:** 48px an hour. The gutter labels read "9 AM", in grey,
  centred on their line, with the first one hidden. The hour lines are
  plain, with a line down the gutter and no half-hour lines.
- **Chips:** events are solid chips with 4px corners and a hairline of
  ground between neighbours. The title is bold, with Google's times under
  it ("10 – 11:15am"), then the room or place.
  - A class uses its course's ink.
  - The student's own events use the accent, as Google gives your own
    calendar its blue. They no longer say "your calendar", and a Zoom link
    is not shown as a place.
- **What has ended** is a pale chip with coloured text.
- **Now** is a dot and a line in the accent. Coast keeps red for deadlines,
  so it does not use Google's red. The line runs behind the chips, which
  keeps Ari's 2026-09-28 rule that it never covers a class.
- **Deadlines** are small red-outlined tags at their time.

The tooltip and the phone's rows keep 24-hour times; the chips and the
gutter use 12-hour.

## Supersedes

How the day looks in `2026-09-29-your-day-reads-as-a-calendar.md`: its
16px rows, dashed half hours, tinted blocks and inset bar.
