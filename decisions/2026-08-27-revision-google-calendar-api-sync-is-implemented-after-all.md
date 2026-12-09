---
title: "REVISION: Google Calendar API sync is implemented after all"
date: 2026-08-27
status: accepted
owner: Ari
---


**Revises the .ics-only decision above.** `.ics` export stays as the no-auth
fallback; direct Google writes are now the primary path, on request.

**How it is safe to write before I can run it.** The OAuth handshake needs
`credentials.json` and a browser, so it is untestable here — but everything that
decides *what* to write is tested against a fake service (7 tests). That is where
the destructive bugs live: duplicating every event on re-run, or wiping a
hand-edited entry.

**Three deliberate constraints:**

1. **Scope is `calendar.events`, not `calendar`.** The token cannot delete a
   calendar, change sharing, or read anything but events. Least privilege on a
   grant that lives in `token.json` indefinitely.
2. **Idempotency via `extendedProperties.private.canvas_agent_uid`.** Google
   assigns its own event ids, so re-runs match on our tag: found → update in
   place, not found → insert. Without this, every run double-books the semester.
   This is what the original TODO asked for.
3. **`sync_events()` never deletes.** An over-eager cleanup pass that mistakes a
   hand-edited event for a stale one destroys work that cannot be recovered.
   Stale blocks are removed by hand.

**`timeZone` is set explicitly on both ends** of every event. A naive `dateTime`
makes Google fall back to the calendar's default zone, which silently shifts
every class the moment that zone differs from the campus's.

**Still blocked on the user:** `credentials.json` is an OAuth client only Ari can
create in the GCP console. The missing-file path raises with the four console
steps rather than a stack trace, because that file is the one part of this that
cannot be automated.
