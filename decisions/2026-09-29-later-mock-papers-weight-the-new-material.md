---
title: Later mock papers weight the new material
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29: "as the exams get scheduled they need to account for the
new material too". Extends `2026-09-29-mock-exams-come-in-two-rounds.md`.

Every paper is already staged from everything taught by its day. Now a paper
staged after others for the same exam were written also knows what is new:
`new_since` is the latest `through` date among the written papers, each note
and piece of material in its brief carries `new: true` when it was written or
posted after that date, and `new_rule` tells the writer to weight the paper
toward the new material, since the earlier papers tested the rest. Round one,
with nothing written before it, carries neither.
