---
title: "CORRECTION: the Canvas watch was never actually in the daily job"
date: 2026-08-28
status: accepted
owner: Ari
---


**Retracts the claim in the 2026-08-28 watch entry that it was "wired into the
launchd job ahead of the calendar fill."** It was not. The edit was a string
replacement whose target did not match — a comment line sat between the two lines
being targeted — so it failed silently, and the claim was made without checking
the file. `git show ee77976:scripts/run-calendar-fill.sh | grep -c canvas_watch`
returns 0.

Consequence: for that period the 7am job ran only the calendar fill. Nothing was
lost (the watch reported "no changes" on every manual run), but the automation
was not running.

**How it surfaced:** the same silent-replacement failure swallowed the audit edit
today. Grepping the log for the stage banners — rather than trusting the script's
exit code — is what exposed both.

**Two process fixes, not just the one-line fix:**

1. `run-calendar-fill.sh` is now written wholesale rather than patched, and each
   stage prints a banner (`--- canvas watch ---`, `--- calendar fill ---`,
   `--- calendar audit ---`) so a missing stage is visible in the log.
2. The final line reports every stage's exit code, not just the fill's:
   `run end (fill exit 0, watch 0, audit 0)`.

**Verified through launchd itself**, not the shell:

    === 2026-08-28 17:44:06 EDT run start ===
    --- canvas watch ---      no changes
    --- calendar fill ---     0 inserted, 267 updated
    --- calendar audit ---    expected 267 | live 267 | MISSING 0 EXTRA 0 DUPLICATE 0
    === run end (fill exit 0, watch 0, audit 0) ===

**Lesson: an exit code is not evidence a stage ran.** The wrapper exited 0
throughout the period when a whole stage was missing.
