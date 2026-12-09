---
title: Speed work ships with a count that only goes down
date: 2026-09-25
status: accepted
owner: Ari
---

## What changes

Every change made to make Coast faster lands with a deterministic count
that a test pins exactly, and the count may only go down. Milliseconds
never fail a build: they are too noisy. Before optimising a count, show
that it tracks the time a student or the suite actually spends.

Ari, 2026-09-25, approving it as the standing method after the first
pass: "do it".

## Why

Taken from Anthropic's "How we made claude.ai 3x faster in two weeks"
(claude.dev, 2026-09-23): once there is a number to beat, it can be driven
down; once it is a ratchet, the win cannot quietly decay. Coast's first
pass (plan `00-inbox/2026-09-24-measure-then-ratchet-plan.md`):

- Every request is timed: a `Server-Timing` header and one log line per
  request (route template, status, ms). The web process had been dropping
  every INFO line; it now keeps `coast_server`'s.
- `tests/server/test_perf.py` pins exact SQL query counts: the dashboard
  (83), `/review` with a card due (23), `/week` (3), and the connector tools
  the nightly agent calls on every run (`whoami`, `list_work`, and per item
  `get_item`, `submit_draft`). The day after it landed it caught another
  session's change (fcba867) adding two dashboard queries; that change was
  already committed, and was fixed twenty minutes later (70baf74). A ratchet
  guards only a suite that runs before the commit, not after.
- The suite's time was 82% page builds that each made 24 live Canvas
  requests; live-render tests now reuse an identical build (840 s to 517 s).

## How to apply

- A change that lowers a count lowers its ceiling in the same commit.
- A change that raises one says why in its commit message and raises the
  ceiling there, never in a later commit.
- A new hot route or tool gets a ceiling when it is added.
- Counts are measured on a pinned clock, since several pages skip work
  when no class is left in the term, and on data that takes the expensive
  branch (a due card, a staged item), not the empty page.
- Wall-clock time is read from production (`fly logs`, `timing ` lines),
  not asserted in tests.

## Not decided here

Replaying recorded Canvas responses in the test suite instead of calling
Canvas live. It would remove the rest of the suite's Canvas traffic, but it
changes what the tests check; it needs its own decision.
