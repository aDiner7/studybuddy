---
title: Careers is on for every student in Muse
date: 2026-11-11
status: accepted
owner: Ari
---

# Careers is on for every student in Muse

Builds on [Careers is open to every account](2026-11-10-careers-is-open-to-every-account.md), which let any student turn Careers on but left it off until they did.

**Context.** Ari, 2026-11-11: Careers "should automatically be turned on for all users when they connect mcp to muse", and "if students asks muse to switch it off, then muse should switch it off".

**Decision.**
- Muse's `whoami` turns Careers on (`careers.muse_on`) for an account that has never had it on (`careers_plan.started_at` unset). Claude, ChatGPT and other agents do not.
- Once Careers has been on, a `whoami` never turns it back on: a student who turned it off, before Muse or through Muse, keeps it off.
- `coast_write` "careers" (`on` true or false) is how Muse turns it off, or back on, when the student asks.
- Students already in Muse are switched on by their next Muse `whoami`, which opens every run, rather than by a migration: same result by the next night, without a migration identifying Muse grants by redirect.
- Only a Muse grant that holds `read`, `careers` and `admin` turns it on: a read-only Muse would be handed Careers work it is refused, and without `admin` it could not turn Careers off (`coast_write` is admin).
- If the gate is closed again (`careers.GATE`), Muse turns Careers on only for an account given access.

**Known edge.** `started_at` was first recorded on 2026-10-12 (`fdb5dcc`) and never backfilled. A student who turned Careers on and then off before that date has no marker, so Muse would turn it back on. Accounts migration 0148 switched off at the 2026-10-24 gate did not choose off; those with a marker stay off. Both sets are small and were not sized against production.

**Cost.** Each Muse `whoami` reads one more row; the per-tool query counts in `test_perf.py` call `tools.call` directly and are unchanged.
