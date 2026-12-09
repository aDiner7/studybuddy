---
title: "Scope narrowed to `calendar.app.created`; the agent owns its calendar"
date: 2026-08-28
status: accepted
owner: Ari
---


**Supersedes the `calendar.events` scope chosen yesterday.**

**Trigger:** creating a test calendar. `calendars.insert` is not in
`calendar.events`, so the obvious move was to widen the scope. Checking the
Calendar API discovery document instead turned up a strictly better option.

**Decision:** the OAuth scope is `calendar.app.created` — *"Make secondary Google
calendars, and see, create, change, and delete events on those calendars."*

**Why this is a narrowing, not a widening.** `calendar.events` can edit events on
**every calendar the user owns**, which is far more power than writing class
blocks needs. `calendar.app.created` grants **no access at all** to calendars
that already existed. The token cannot read, edit, or delete anything of Ari's —
only what this agent made itself.

**The tradeoff, stated plainly:** events cannot be written to `primary` under
this scope. That is also the better product shape — one sidebar toggle hides
every class block, and deleting that one calendar removes all of them at once,
which `sync_events()` deliberately cannot do.

**The constraint it introduced.** `calendarList.list` is *outside*
`calendar.app.created` (verified against the discovery doc), so a calendar this
app created cannot be found by name later. Its id must be remembered in
`data/cache/google_calendar_id.txt`, or every run silently creates another
duplicate calendar. `ensure_calendar()` resolves in order:

1. `GOOGLE_CALENDAR_ID` from `.env` — verified, **never** replaced. A hand-set id
   is the user's decision and must not be silently swapped.
2. The remembered id, if `calendars.get` still finds it.
3. A new calendar, whose id is then remembered.

A remembered id that 404s means the calendar was deleted in the Google UI —
recreate rather than failing every subsequent run. Pinned by tests.

**Cost:** if `data/cache/` is wiped, the next run creates a second calendar
rather than reusing the first. Setting `GOOGLE_CALENDAR_ID` in `.env` after the
first run makes it durable. Acceptable — the failure is visible and harmless.
