---
title: "Calendar fill writes .ics, not the Google API"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** `calendar_sync.py` builds events and writes `.ics`. It does not
call the Google Calendar API.

**Why:** the API path needs `credentials.json`, an OAuth client only Ari can
create in the GCP console, plus a consent flow. Writing an API client ahead of
those credentials means shipping untested code against an interface I cannot
exercise. An `.ics` import reaches the same calendar today, and Google's importer
honours `UID`, so re-importing an updated file replaces events rather than
duplicating them — the same idempotency the original TODO wanted from
`extendedProperties.private.canvas_agent_id`.

**Cost:** import is a manual step, and `.ics` import cannot *delete* an event
that disappears from the source. Revisit if the manual import becomes annoying,
or when a deadline feed makes re-sync frequent.
