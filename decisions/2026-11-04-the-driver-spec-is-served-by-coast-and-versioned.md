---
title: The driver spec is served by Coast, versioned, and declared on calls
date: 2026-11-04
status: accepted
owner: Ari
---

Everything that makes an external agent drive Coast correctly — the nightly
contract, the Careers fill rules, the claim's meaning, stop-before-Submit —
lived in one-off skills and runbooks on one machine: Muse's
`coast_careers_muse` skill, the nightly cron body, the fill rules set on
2026-10-13/21. Another host (Claude, ChatGPT, Codex) driving the same
connector had none of it, and a change to the protocol reached a deployed
driver only when someone updated its local copy.

## What is decided

1. **Coast serves the driver spec itself** (`src/coast_server/driver.py`,
   its text in `driver.md` beside it, as the Careers playbook is served):
   `coast_read` what `driver`, and `careers_read` what `driver` on the
   Careers connector, return the spec text, its integer version
   (`driver_spec: 1`) and a machine-readable manifest — each tool's scope
   from the permissions spec, the four contracts' tools and scopes, the
   claim, idempotency and the error taxonomy — so a host can preflight a
   contract before starting it. `whoami` and `careers_whoami` name the
   version; `initialize`'s instructions tell the agent to read it at the
   start of a run. No new tool: a new `what` behind the doors, per the
   2026-10-02 decision.
2. **A driver declares the version it follows on any call**, as a
   `driver_spec` argument beside the call's own arguments. It is a protocol
   field, never a tool argument: `tools.call` (and the Careers connector's
   dispatch for its own tools) takes it off before the tool's model sees
   the arguments. Mounted school tools on the Careers connector meet it in
   `tools.call`, as they meet everything else there.
3. **A write declaring a version below `min_write_spec` is refused**, with
   a structured error (`stale_driver_spec:`, both versions named, and the
   way back). Reads and `whoami` are never refused for it: a stale driver
   can always read the new spec. The gate costs no query — it runs on the
   arguments alone, before the tool.
4. **`report_run` keeps the declared version in the run's record**, beside
   the client it already stamps (2026-09-16), so Coast can see which
   protocol produced a run. `report_apps` takes the same field on the
   Careers connector.
5. **Versioning:** the version is an integer and a breaking change bumps
   it; Coast keeps serving the previous version's contracts for one release
   and `min_write_spec` moves only when a version stops being writable, so
   a deployed driver never breaks mid-semester without first being refused
   with the reason.

## What it costs

One more field on every answer a driver reads first, and a protocol field
drivers must be taught to send — taught by the spec itself and by
`initialize`, so it reaches a driver on its next session. A driver that
never declares a version is never refused: the refusal binds only a driver
that says it follows a version Coast no longer takes writes from.
