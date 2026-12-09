---
title: "Finished courses never reach the calendar"
date: 2026-08-28
status: accepted
owner: Ari
---


**Decision:** `is_finished()` returns true when `term_end` is before today, and
`class_events()` returns `[]` for such a course. `class_events` takes an optional
`today` so the rule is testable without depending on the real clock.

**Why:** MAT-1160 ended in Fall 2025 but still had complete meeting times, so the
fill cheerfully wrote a dead Precalculus class onto a 2026 calendar. Fixing this
by deleting the extract would have been wrong — the extract is still true and its
grading data is still the corpus. The bug was the missing rule, not the data.

**A missing `term_end` is NOT treated as finished.** MAT-1412 has no term dates;
unknown is not over. Pinned by a test.

**Consequence:** `sync_events()` still never deletes, so a course that becomes
finished leaves its already-written events in place. The MAT-1160 block already
on the calendar was removed by a one-off targeted delete matched on its
`canvas_agent_uid` — not by a cleanup sweep, which remains deliberately absent.
