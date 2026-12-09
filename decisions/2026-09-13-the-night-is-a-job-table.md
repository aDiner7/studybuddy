---
title: The night is a job table, not an alarm clock
date: 2026-09-13
status: accepted
owner: Ari
---

## Decision

Every linked student's night is a row in a `jobs` table: one per student
per campus date, queued from 01:00, claimed through a database door under
a two-hour lease with `SKIP LOCKED`, run one at a time, retried after
fifteen minutes up to three attempts, and picked up again after a worker
restart at any hour. The backup moves to 04:00 by the clock and the 07:00
check reports a queue whose oldest due job has waited three hours. The
manual command `python -m coast_server.nightly` stays.

## Why

Codex's architecture review (2026-09-10) named the clock-driven,
sequential nightly run as the first thing to break: a restart at 00:59 or
02:00 skipped the night, a student whose night crashed got nothing until
tomorrow, and a slow student delayed everyone behind. A Postgres table
gives durable execution with no Redis and no queue platform, and its
shape (a lease, a worker column, `SKIP LOCKED`) is what a second worker
would need; that worker would also need lease renewal and fencing of the
night's own writes, because this is at-least-once execution, not exactly
once (Codex pass W). Only the latest due date is enqueued: a multi-day
outage does not backfill the nights it missed. The dead-man's switch
hears a heartbeat once per night, when the queue for that night is empty
after at least one job ran.

## What it does not do yet

No concurrency above one worker, no priority lanes, no per-university
fairness. Those come when a hundred students need them; the table is
ready for them.

## Supersedes

The "queued at 01:00 ... retried three times with backoff" sentence of
hosted-behavior §4 as written on 2026-09-07, which described the intent
but not a mechanism: the worker slept until 01:00 and ran the students in
a loop.
