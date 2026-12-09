---
title: Status is shelved
date: 2026-09-29
status: accepted
owner: Ari
---

# Status is shelved

**Context.** Ari, 2026-09-29: the Status tab (grades by class, the term's GPA pace, attendance) is not working properly.

**Decision.** Status comes off the rail and out of the page. `?tab=status` opens Today. `dashboard.SHELVED` holds `"status"`, and emptying that set brings the tab back. `_tab_status`, its icon and its CSS rules stay, and its tests now call `_tab_status` directly. The card behind it is still computed on every load, because the connector's `get_grades` reads it.

**Consequences.** A student's agent still answers grade questions from the same numbers. Whatever is wrong with them is not fixed by this entry; that is the work before Status comes back.
