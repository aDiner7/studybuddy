---
title: "The scheduled run prunes a dropped course's class blocks"
date: 2026-09-03
status: accepted
owner: Ari
---

**Decision.** `run-calendar-fill.sh` passes `--prune` to `calendar_fill.py`
on every scheduled run. The prune is scoped four ways: only events carrying
this agent's uid tag; only the class-block family (never study blocks or
Canvas deadlines, which their own producers own); only events whose own
start is today or later, checked client-side rather than through Google's
`timeMin`, whose effect on a recurring master is unverified; and only under
courses archived by `roster_sync.py` plus the individual live BLOCKS that
produced an event this run. A run with no events at all still prunes,
because a student who dropped their last course is exactly that run. An old
weekly-rule master is neither kept nor deleted: its rule is truncated at the
floor, once, so past classes stay and future ones go. An empty prefix list
means there is no family to prune under, and the prune is skipped; it never
means unscoped. Codex's third pass caught that a falsy check had made those
the same, which would have swept every study block and deadline on a run
with no class blocks.

**Why.** Ari, 2026-09-03: "it must prune if a student leaves a class." Before
this, dropping a course archived its extract, so the fill stopped producing
its events -- but the prune's prefix list was built from the live extracts
only, so the dropped course's blocks were invisible to it and stayed on the
calendar for the rest of the term, and the scheduled run never passed
`--prune` anyway. The first live case was smaller: FYWR-1020's professor
cancelled Tue 12/8, and the block sat there until someone ran the prune by
hand.

**Why the floor at today.** A dropped course's past classes happened, and a
finished course (`is_finished`) produces no events at all. Without the floor
the first scheduled prune would have erased MAT-1160's whole history.

**Fail closed.** A live block that yields no events (a term date removed,
clock times missing) is incomplete, not cancelled, so its prefix is left out
and it keeps its calendar; an event whose start cannot be read is kept; a
stale `archived/` copy never overrides a live extract. Codex's two review
passes caught that the first draft would have deleted a still-enrolled
course's whole term, and the second a single missing block's. The price is
the one edge the docstring on `class_uid_prefixes` had wanted: a live block
whose every date is cancelled keeps its stale events until someone archives
the course or prunes by hand.

**Cost.** A delete answered with 410 Gone counts as done, so two overlapping
runs no longer fail on each other's work. Truncating a master is a `patch`,
the one write in the prune that is not a delete; it is logged as a cut and
not counted as a removal, because the master stays.
