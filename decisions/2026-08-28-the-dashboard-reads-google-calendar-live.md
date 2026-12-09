---
title: "The dashboard reads Google Calendar live"
date: 2026-08-28
status: accepted
owner: Ari
---


**Answering "does it auto-update?" honestly: it did not, and now the half that
matters does.**

A published artifact is a snapshot, and the launchd job cannot republish it. But
a page can declare the `mcp` capability and call the viewer's own claude.ai
connectors — and **Google Calendar is one of them**. Since this tool already
writes every class and deadline *into* Google Calendar, the dashboard can read
its own output back, live, from a phone.

**Progressive enhancement, one file.** The page still renders completely from
data baked in at build time, so it is correct opened from disk or in any viewer
that does not serve the capability. When the viewer answers, the same regions —
next class, today, this week, due next — are re-rendered from
`watchTool("Google Calendar", "list_events", …)` with a 5-minute refetch. The
status line says which is showing: `local copy` → `live · as of HH:MM`.

**What stays snapshot-only, stated rather than hidden:** notes, quizzes, drafts,
shadow status and the review count are files on the Mac with no route to a web
page. Those refresh on the daily republish.

**Observed, not guessed.** The guidance is explicit that a page must not call a
connector tool on an assumed shape, so a real `list_events` call was made first:
`{events: [{id, summary, location, description?, start:{dateTime,timeZone},
end:{…}, status}], timeZone}`. **One shape could not be observed: an all-day
event**, because zero deadlines exist yet. The all-day branch is written against
the shape this tool itself writes (`start.date`), and it builds the date in
**local** time — a date-only string parses as UTC midnight, which lands a day
early west of Greenwich.

**Failure design, per the capability's own doctrine:** seven error codes branch
separately — `needs_reauth` says reconnect, `server_not_connected` says add the
connector, `not_granted` says access was declined, `blocked_by_policy` and
`approval_required` say not permitted here, transient codes say unreachable.
Never one generic banner, because each has a different fix. Transient failures
keep the baked copy visible rather than retracting to blank.

**Cost:** declaring `mcp` bars public sharing of the artifact. It is private, so
nothing is lost.

**Verified on device 2026-08-28:** opened on Ari's phone, header reads `live` —
the `mcp` capability resolved, the connector answered, and the schedule rendered
from Google Calendar rather than the baked copy. The all-day (deadline) branch
remains unverified against real data, since no assignment exists yet.
