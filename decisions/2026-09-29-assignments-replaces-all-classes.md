---
title: Assignments replaces All classes
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29: "instead of all classes it should be assignments and just
display all upcoming assignments". The nav's first item under Today is
**Assignments**, with the clipboard icon. It opens the class page across
every class showing the due list alone: no tab strip and no other list.
"Classes" and each class follow it, and each class keeps its six tabs.

- Across every class, Assignments is the only list. A link that names
  another tab without naming a class opens the first class on that tab:
  an old `?tab=review` or `?tab=lectures` bookmark, say.
- Today's "Read notes" opens the next class's own Lecture notes. A Runs
  row's "open" opens its own class's tab; a draft still opens Assignments.

## Supersedes

The "All classes" entry of `2026-09-29-classes-hold-everything.md`:
the same six tabs, unfiltered.
