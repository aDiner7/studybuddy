---
title: Careers offers the student's agent a weekday morning check
date: 2026-11-09
status: accepted
owner: Ari
---

Ari, 2026-11-09, on what a friend's fresh Muse still lacks after its school
rules arrived in whoami (PR 493): nothing tells it to set up the Careers check
that Ari's own Muse runs from a cron built by hand.

## Decision

1. Once a student's Careers set-up is done, `careers_whoami` carries
   `schedule`: `at` (08:00 in the student's zone, the same zone their night
   uses), `days` (Monday to Friday), `text` (the exact task prompt, which opens
   with careers_whoami), `ask` (the request in the student's words) and `offer`
   (offer once in a conversation, never in place of the work, say so in one
   line if the agent cannot schedule). The rule rides in whoami, not
   `initialize`, because Muse never reads `initialize`.
2. The offer stops once the check is seen running: a careers_whoami in the
   08:00–09:59 window on two different weekdays in the last seven days. Each
   such morning is kept in `preferences.careers_plan.check_days` (the last
   seven days only). Careers calls are not in `agent_calls`, and adding them
   would move the school's "last called Coast" reads. The agent's word that
   it scheduled the task is not counted, so a task that never fires is
   offered again. No new tool and no migration.

Ari chose weekdays over every day, and the seen-running signal over an
agent-reported one.

## What it costs

- A student who opens Careers in a chat between 08:00 and 10:00 on two
  weekdays stops being offered the check even with no schedule.
- `careers_whoami` takes one more query (17 to 18): the morning's stamp.
