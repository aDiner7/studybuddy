---
title: The first run starts on the token paste, and the student can ask for one
date: 2026-09-15
status: accepted
owner: Ari
---

## What was decided

Linking Canvas queues a server run at once, as a job of kind `now` in the
same `jobs` table the night uses. The student may also ask for one from
the setup page or from Settings: one `now` job per student per campus
date, on top of the nightly row.

## Why

The trial of 2026-09-15 found that pasting the Canvas token stored it and
started nothing. `hosted-behavior.md` §3.3 had promised an immediate first
ingest since the spec was written, but no code did it: a student who
signed up in the afternoon saw an empty dashboard until 01:00 the next
morning, which reads as a broken product on the day they pay. The
roommate also asked how to run the sweep by hand and there was no answer.

## How

A new kind in the jobs table rather than a second mechanism, so the run
the student asked for is claimed, leased, retried and recorded exactly as
a night is, and one worker still runs one student's work at a time. The
uniqueness the table already enforces on `(student, kind, date)` is the
rate limit: a second press changes nothing. A student with no stored
Canvas token queues nothing, because such a run could only fail three
times and say nothing useful.

## What this is not

Not a change to when the night runs (01:00 campus time, unchanged), and
not the student choosing their agent's schedule, which is their own
scheduled task and still open.

## Consequences

- The setup page reports the run and refreshes itself while one is open.
- The 07:00 check counts these jobs, so a `now` job stuck for three hours
  alerts like a night: correct, since it means the worker is stuck.
- Migration 0032 widens the `kind` check; its downgrade drops such rows.
