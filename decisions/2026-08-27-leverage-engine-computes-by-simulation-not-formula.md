---
title: "Leverage engine computes by simulation, not formula"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** `points_at_stake` = simulate(full credit) − simulate(zero), running
the real Canvas grading algorithm, rather than an analytic
`weight × points/group_total`.

**Why:** with `drop_lowest` set — which is common — the marginal value of the
assignment that would be dropped is effectively zero. An analytic formula
reports its full nominal weight and tells me to spend hours on work that cannot
move my grade. That is precisely the failure this tool exists to prevent.
Simulation also handles `never_drop`, weight renormalization,
`omit_from_final_grade`, and ungraded items for free, because the algorithm
handles them rather than the formula.

**Cost:** must implement Canvas's grading algorithm correctly, which is more work
than a formula and is itself a source of bugs. Mitigation: the simulator must
reproduce the totals Canvas already displays before anything downstream is
trusted. That is the acceptance test.
