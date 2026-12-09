---
title: "REVISION: current-total parity is not a sufficient acceptance test"
date: 2026-08-27
status: accepted
owner: Ari
---


**Revises the mitigation in the 2026-08-27 "Leverage engine computes by
simulation" entry, which named reproducing Canvas's displayed totals as *the*
acceptance test.**

**Why it is not enough:** errors cancel, rounding hides them, and a matching
course total can coexist with the wrong assignments dropped — which is exactly
the state that produces a wrong SKIP.

**Decision:** acceptance is the fuller suite — per-group totals, dropped
assignment ID comparison, and What-If probes that deliberately force a drop
switch. Total parity is a smoke test, not a gate.

**Cost:** more test fixtures and live What-If probing before anything downstream
is trusted.
