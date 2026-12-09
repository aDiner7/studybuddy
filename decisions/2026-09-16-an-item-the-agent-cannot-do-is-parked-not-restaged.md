---
title: An item the agent cannot do is parked for the student, not staged again every night
date: 2026-09-16
status: accepted
owner: Ari
---

**What happened.** student U's first agent run (2026-09-15) was handed ten
items. Two were FIN-1408 homeworks that need a live Bloomberg Terminal
login, screenshots of it, and a certificate earned in his own account. His
Claude read them, said so, and skipped them, correctly. Coast recorded the
skip in the run and left both items queued, so they would have been staged
at his agent again every night, each night costing a slice of his Pro
usage and a demoralising report that "6 of 10 items were never doable".

The local build has two answers to this and the hosted build had neither.
`coast.homework.undraftable_reason` skips at staging what is mechanically
undraftable: a tool-only assignment Canvas holds no prompt for, and an
ungraded one. And a drafting session that cannot start an item writes
`Needs you: ...` into the brief, which the dashboard shows as waiting on
the student. That rule is explicit that the reason is written by the
session and never inferred from the prompt, because "propose" and "choose"
appear in plenty of ordinary assignments.

**Decision.** Both, in the hosted build.

1. `stage_homework` applies `undraftable_reason` and stages nothing for an
   assignment it names.
2. `report_run` parks an item the agent names in `skipped` by its id: the
   status becomes `needs_you`, the agent's reason is stored beside it, the
   claim is released, and the item leaves `list_work`, `get_item` and
   `whoami`'s counts for good. An item that already has a submission is not
   parked, and a key that is not an item id stays in the run record as
   words. The Due tab and the draft cell say "Waiting on you: <reason>" in
   the agent's own words. The task text, the Muse prompt and the tool's
   description tell the agent to key `skipped` by id. Migration 0037 adds
   the state and the column.

**Why the agent, not a rule.** Coast cannot tell from a prompt that an
assignment needs a Bloomberg login; the agent that read the whole brief
can, and it is the only party that has. A keyword rule would either miss
these or bury draftable work behind a false "needs you".

**What it costs.** A parked item stays parked. There is no button to
re-queue it yet; a changed assignment on Canvas stages as a new version
and starts over, which covers the common case. An agent that skips
carelessly parks real work; the reason is shown, so the student sees it
the same day.
