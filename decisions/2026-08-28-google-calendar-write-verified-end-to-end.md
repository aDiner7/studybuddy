---
title: "Google Calendar write verified end to end"
date: 2026-08-28
status: accepted
owner: Ari
---


**First run:** 29 inserted, 0 updated. **Second run:** 0 inserted, 29 updated.
The `canvas_agent_uid` idempotency tag works against the live API, not just a
fake service. 28 PHY-1021 blocks now sit on `primary`.

**A display-only discrepancy that looked like a bug.** Read-back showed
`2026-08-31T23:30:00+03:00`. The stored instant was correct — 20:30 UTC = 16:30
America/New_York, exactly what the syllabus states — but the account's primary
time zone was **(GMT+03:00) Israel Time**, so every class would have *displayed*
at 11:30pm. Changed to (GMT-04:00) Eastern Time - New York in Google Calendar
settings; read-back now shows `16:30:00-04:00`, and `-05:00` after the November
DST change, which is correct for both.

**Worth keeping:** sending a naive `dateTime` plus an explicit `timeZone` was the
right call. Had the events been sent as bare instants, they would have been
pinned to the wrong wall-clock time and the timezone fix would not have corrected
them.

**Scope proof:** `calendars.get` returned 403 insufficient scopes, confirming the
token really is limited to events and cannot read or alter calendar settings.
The timezone change had to be made by hand in the Google Calendar UI.
