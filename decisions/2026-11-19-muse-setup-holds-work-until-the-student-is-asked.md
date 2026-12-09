---
title: Muse's setup holds the work until the student is asked
date: 2026-11-19
status: accepted
owner: Ari
---

# Muse's setup holds the work until the student is asked

## Context

Ari, 2026-11-19: a friend set up in Muse was never offered the overnight runs and never asked to connect Gmail
or Drive, and the consent page had Read only pre-picked. The pre-pick fix and the run-first order (decision
2026-11-16) were built on `feat/muse-first-batch` and never rode a train. Muse's setup script asked for nothing
about Gmail or Drive; Claude's always did. An instruction is a request Muse can skip, and it skipped the night
offer twice (2026-11-10, 2026-11-19). A hook cannot reach the student's Muse; the server is where a step can be
made unskippable.

## Decision

- **The gate.** Past Muse's first batch (a run has reported after a school item was written), `list_work`
  refuses with `setup_owed` until setup is saved, naming what to ask. Setup is saved once `preferences.goal`
  is set, by `coast_write` "setup" or the site's questions page, so a student set up before today never meets
  it. Only Muse; only `list_work` (`get_item` by id is not gated, as with the first batch).
- **Setup takes the student's answers.** `coast_write` "setup" requires `night` (yes/no), `gmail` and `drive`
  (connected/declined). They are kept only in the call log; required so Muse has to ask before saving.
- **Muse's script asks for Gmail and Google Drive** after `report_run`, with the night offer, then saves setup,
  then calls whoami and schedules `nightly.ask` on a yes.
- **No work-waiting hold during setup on list_work and get_today** either (it was already so on whoami, 2026-11-16),
  so the script's "start now" is not contradicted by "do nothing until they say yes".

This lands with decision 2026-11-16 (run first, three items, Read and write pre-picked for Muse).

## Costs

- A student who closes the chat after the first run gets no more work until they answer; the next run says so
  in its last message. That is the point, and costs one reply.
- A Muse that ignores `setup_owed` writes nothing more; the refusal text is the only catch.
- The answers are not stored as data; diagnosing one means reading `agent_calls`.
