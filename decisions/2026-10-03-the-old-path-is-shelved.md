---
title: "The old path is shelved: every account is on the agent path, and every account but Ari's is deleted"
date: 2026-10-03
status: accepted
owner: Ari
---

# The old path is shelved

Supersedes *The agent path is an opt-in switch per student* (2026-10-02) and amends *Connector path
is a test* (2026-10-02): the agent path proved itself live in Claude, so it is the only path.

## Decision

- **Everyone on the agent path.** Migration 0078 sets `preferences.agent_path` for every row, makes it
  the default, gives every student without a preferences row one, and a trigger gives each new
  student theirs at sign-up. The admin page's on/off switch is gone.
- **Shelved, not deleted** (Ari). The old path's code (Coast's own drafting, sorting and syllabus
  reading for students off the path, the site's own setup steps, the calendar feed) stays in the repo,
  unreachable, under the tag `old-path-2026-10-03`. Its tests switch a student off the path to keep
  running. Removing it is a later decision of its own.
- **Every account but Ari's deleted** (owner@example.com, the admin), by
  `python -m coast_server.purge --keep owner@example.com`: a list by default, `--yes` to delete.
  Each account goes the admin page's way: Stripe cancelled first, now and with no refund (Ari), then
  `account.delete_account`. Ari tells the comped teammates himself; Coast sends nothing.
- A backup is taken before the purge.

## Not proven

The ChatGPT version of the agent path has not run in real ChatGPT.
