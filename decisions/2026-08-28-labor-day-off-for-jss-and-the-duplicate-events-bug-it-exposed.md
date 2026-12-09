---
title: "Labor Day off for JSS, and the duplicate-events bug it exposed"
date: 2026-08-28
status: accepted
owner: Ari
---


**Ari confirmed JSS is off on Labor Day**, not only MYP. Adding 2026-09-07 to the
exclusions surfaced something worse.

**The bug: every Zman class was doubled on the real calendar.** Switching a
course from a weekly rule to explicit dates changes its uid shape —
`...-block0@` becomes `...-block0-2026-09-07@` — so the old recurring event is
never matched and never updated. `sync_events()` deliberately never deletes, so
the orphan simply stayed alongside the new dated events. Deleting the Labor Day
blocks is what revealed it: seven events on one day where there should have been
four.

**Fix: `prune_orphans()`, opt-in via `--prune`.** It removes only events carrying
this agent's `canvas_agent_uid` whose uid the current extracts no longer produce.
Two details that matter:

- Google's `privateExtendedProperty` filter needs an exact `key=value` and cannot
  wildcard on the key, so the listing is unfiltered over a window and the tag is
  checked client-side. The first implementation used a wildcard-style filter and
  silently reported 0 orphans while 7 existed.
- `singleEvents=False`, so a recurring series is seen once as its master rather
  than deleting every expanded occurrence individually.

Automatic deletion is still refused; `--prune` and `--dry-run` make it a
deliberate act. Live: 7 orphans removed, 0 duplicates remaining.

**The no-class calendar is now tracked data, not a throwaway script.**
`data/yu-no-class-days.json` splits `all_schools` from `uts_only`, because
PHY-1021's syllabus proves Yeshiva College **meets** during the UTS Chanukah
break. Terms end differently too: UTS 12/17, general 12/23.

**The general-term courses were wrong as well.** FYWR-1020, POL-1101 and POL-1301
were weekly rules and would have landed on every chag. They now carry explicit
dates from the same source.

**Verified on the live calendar:** Labor Day 0 blocks, Yom Kippur 0, Sukkot week
0, Thanksgiving 0, and the Chanukah week correctly keeps 8 Yeshiva College blocks
while the Zman courses are off.
