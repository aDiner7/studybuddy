---
title: submit_draft's query ceiling is raised to 19 after the fact, once
date: 2026-10-17
status: accepted
owner: Ari
---

The homework paraphraser (81cd0e9, decision 2026-10-17 on the paraphraser)
added `_work_item_kind`, which reads a doc's item kind in a student scope of
its own before the store: two statements, a `set_config` and the `SELECT`.
It reached master without raising `submit_draft`'s ceiling (17), so master
went red. The speed rule
(`2026-09-25-speed-work-ships-with-a-count-that-only-goes-down.md`) says a
raise comes in the commit that adds the statements, never later.

This is an exception to that rule, once, as fcba867/70baf74 was: the ceiling
is raised to 19 in a later commit with this reason. Folding the read into
`_submit`'s own scope (Codex's suggestion) would keep 17 but run the
paraphraser, seconds of spaCy work, inside the store's transaction, holding
its locks; that trade is a change of its own, not a fix to a red master.
Ari asked for the ceiling fixed and the deploy made (2026-10-17).
