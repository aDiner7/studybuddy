---
title: "Weighted grading periods: refuse rather than guess"
date: 2026-08-27
status: accepted
owner: Ari
---


**Decision:** if a course uses weighted grading periods, the tool emits **no
verdict** for that course until they are implemented.

**Why:** an unimplemented grading period does not degrade gracefully — it
produces a confident, wrong grade. Refusal costs one course's advice; a wrong
SKIP costs the grade the tool exists to protect.

**Cost:** possibly no advice for a course I care about. Accepted. Detect first,
then decide whether to implement.
