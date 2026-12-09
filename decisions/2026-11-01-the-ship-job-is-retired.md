---
title: The ship job is retired
date: 2026-11-01
status: accepted
owner: Ari
---

# The ship job is retired

Supersedes [A reviewed master commit ships itself from Ari's Mac](2026-10-08-a-reviewed-master-commit-ships-itself.md). Its hand-deploy replacement already stands in [Code lands on numbered merge trains, tested in 32 cloud shards and reviewed once](2026-10-27-code-lands-on-numbered-merge-trains.md), which said nothing deploys on a merge but did not name the 2026-10-08 decision.

**Context.** `com.coast.ship` stayed loaded on Ari's Mac after trains arrived, and it failed every ten minutes with "run ship.py --root <checkout> --init first", so it shipped nothing. Both decisions read as current. Running `--init` would have started a second review and a second deploy path beside the trains.

**Decision (Ari, 2026-11-01).**

- Nothing deploys Coast on a schedule. After a train lands, the deploy and live probe follow the 2026-10-27 process.
- `com.coast.ship` is booted out and its plist deleted. `install_schedule.py` no longer has a `ship` job, so it cannot return by accident.
- `scripts/ship.py` and `tests/test_ship.py` stay only for the rollback steps in `ship.py`. When a rollback script replaces them, both are deleted.

**Cost.** A landed train waits for someone to deploy it, and nothing ships while nobody is working. The automatic rollback on a failed live check is gone with the job, and it never ran in this period anyway. Until a rollback path is written and drilled, undoing a bad deploy is a manual `fly` step.
