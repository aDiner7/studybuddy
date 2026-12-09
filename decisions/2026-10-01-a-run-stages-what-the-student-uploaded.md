---
title: A run stages what the student uploaded, without waiting for the night
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01. A lecture uploaded at 12:05 still read "Waiting for your
agent's next run" after three Do my work presses that afternoon; each run
found an empty queue. "when user runs do my work with claude, all queued work
needs to happen, not wait for nightly run".

**What was happening.** Filing a lecture or a file saves it. The agent's item
for it was made only by `stage_notes`, inside Coast's 02:00 rebuild, so an
upload was invisible to the agent until the next morning.

**The decision.** Every run opens with `whoami`, and `whoami` now stages what
the student gave Coast themselves: each lecture transcript and each uploaded
deck or reading that has no item yet. It is the same staging the night does
(`staging.stage_uploaded`, which `stage_notes` now calls), read from Coast's
own tables with no call to Canvas. The page's "Waiting for your agent's next
run" is now true as written.

**Boundaries.**

- Only the student's own uploads. What is new on Canvas since the last
  rebuild (a posted file, a new assignment) still arrives with the rebuild:
  reading Canvas takes minutes and a run does not wait for it. Refresh from
  Canvas in Settings remains the way to ask for that today.
- With billing on, an account whose free week has not started is staged
  nothing, as at night (decision 2026-09-25).
- Nothing is staged twice: the night and a second run both find the item
  there.

**What it costs.** `whoami` makes two more queries (13 to 15, the ceiling in
`tests/server/test_perf.py` raised with this reason); both return nothing on
an ordinary run.

Codex pass owed after 2026-10-04.
