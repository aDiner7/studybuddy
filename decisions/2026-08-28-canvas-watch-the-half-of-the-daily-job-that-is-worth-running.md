---
title: "Canvas watch: the half of the daily job that is worth running"
date: 2026-08-28
status: accepted
owner: Ari
---


**Decision:** `watch.py` snapshots the current term to
`data/cache/watch-state.json` and reports the diff. Wired into the launchd job
ahead of the calendar fill.

**Reports:** new course, course gone, syllabus becoming readable, new
assignment, changed due date, removed assignment.

**Design choices that matter:**

- **`diff_state()` is a pure function over two snapshots**, so all the
  interesting logic is tested without network (11 tests).
- **A first run reports a one-line baseline**, not every existing course and
  assignment as "new". A log that cries wolf on day one is a log I stop reading.
- **Exit 10 means "changes found"** — information, not failure. The wrapper
  treats only exit 1 as an error.
- **`--notify` raises a macOS notification.** A change that only lands in a log
  file is a change I will not see.
- **Syllabus becoming *unreadable* is not reported as good news**, and a renamed
  assignment is not reported as a due-date change.

**What it is watching for, concretely:** POL-1301's syllabus is still locked in
an unpublished module, and Canvas holds **0 assignments** across all three
current courses. The first of either is the signal that extraction can run and
that the leverage engine finally has input.
