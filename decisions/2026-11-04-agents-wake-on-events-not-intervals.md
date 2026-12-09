---
title: Agents wake on events, not intervals
date: 2026-11-04
status: accepted
owner: Ari
---

Source: the harness specs Ari directed on 2026-11-04 (`EVENTS.md`, item 2 of
four: push triggers, a shipped driver kit, server-enforced permissions, the
directory listing). Until now every outside agent learnt about Coast by
polling on a clock — Muse's nightly 03:00 run, the weekday 08:00 Careers
check — and the Nov 2–3 course re-hide regression surfaced a day late
because nothing said a class list had changed.

**Decision.** Coast keeps one append-only, per-student event log (migration
0161), and agents poll the feed, not the state.

- An event is metadata only: `id`, `ts`, `type`, the class's code where
  there is one, a one-line summary, a `ref`. Never a body, never document
  contents. A published event is never mutated; agents dedupe on `id`.
- The read is a first-class tool, `get_events` (not a coast_read `what`):
  hooks poll it by name, it carries its own read-only annotation, and its
  query count is pinned like every other tool's. `since` is the cursor;
  `resync_required` answers a cursor older than retention, and the agent
  re-reads state instead of trusting the gap.
- Retention is 30 days, pruned by a SECURITY DEFINER function from the
  nightly run (the app role rightly cannot prune across students).
- Events are appended inside the transaction that makes the change, at the
  write points that already exist: staging's inserts (`work.queued`), a
  stored submit (`work.completed`), hide/show course (`courses.changed`),
  the board sweep's pull (`careers.lead`). `deadline.changed`,
  `grade.changed` and `account.notice` are reserved in the type list; their
  emit points (an ingest diff, token health) are follow-ups, named in the
  change that lands this.
- The nightly run stays as the backstop: events make agents early, the
  scheduled run guarantees nothing is missed. Webhooks are a later slice;
  the feed is the source of truth either way.
