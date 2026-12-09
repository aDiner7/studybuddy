---
title: Membership starts at the agent's first call
date: 2026-10-11
status: accepted
owner: Ari
---

Ari, 2026-10-11: "new users are not getting their cards", then "go" on the proposal below.

Supersedes the trigger in [Membership is a permanent number at the first finished
run](2026-10-03-membership-is-a-permanent-number-at-the-first-run.md), and its "no backfill". Everything
else in it stands: the number is permanent, never reused, and a rolled-back transaction gives it back.

**What was wrong.** The number, the welcome and the card came only from `report_run`. On 2026-10-11 two
students whose agents had used Coast for days had none: one ChatGPT agent called whoami 21 times and never
ran the queue to its end, and one Claude agent wrote 17 drafts and 7 notes and stopped before reporting.

**Decision.**
- `whoami`, the first call of every agent, calls `claim_member_no()` for a student with no number, after
  the free week opens (that door locks the same student row in its own transaction). A member's whoami
  makes no extra query. `report_run` keeps its call for an agent that skipped whoami.
- Migration 0105 numbers, once, everyone who has an agent call and no number, in the order of their first
  call, and sends each the welcome with the card link. It waits on no student row: one busy at release
  is skipped and numbered by their own next whoami.
- A student who signs in and never connects an agent still has no number.

**Cost.** The card now says "your agent connected", not "Coast did work for you". Nearly every agent that
connects goes on to work, and the old rule was costing real students their card.
