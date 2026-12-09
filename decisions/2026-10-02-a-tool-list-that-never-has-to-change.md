---
title: "A tool list that never has to change: what is new in Coast is a new `what` behind two doors"
date: 2026-10-02
status: accepted
owner: Ari
---

# A tool list that never has to change

Ari, 2026-10-02: "we need to solve this", then "go with the two fixed tools".

**Context.** A student's Claude keeps its own copy of a connector's tool
list and does not re-read it when the server changes. After Fly v366 added
five tools, Ari's Claude still held 18 of the 23, and a page calling the new
ones was refused (`blocked_by_policy`) until he pressed "Refresh tools list"
under Customize, Connectors, Coast. Others report a list that stays stale
through Refresh and re-adding (`anthropics/claude-ai-mcp` issues 137 and
1044). Coast cannot make a client refresh, and holds no open stream on which
to say its list changed. What a tool answers, though, is never held back:
every call is live.

**Decision.**

- **No tool is added after this change.** The list is the 23 served on
  2026-10-02 and two doors, `coast_read` and `coast_write`.
- **What is new is a new `what` behind a door.** Each `what` names the tool
  that does it, and is run through that tool: its pydantic model, its
  free-week gate and its rules, unchanged. `coast_read` reaches only
  read-only tools and is marked read-only itself.
- **`coast_write` is for small, undoable things only**, today a flashcard's
  grade. What a student hands in, and what is filed under their name, keeps
  a tool of its own, because a student sets "always allow" or "ask" per
  tool, and one answer for `coast_write` covers everything behind it,
  including what is added later. This is the cost Ari accepted, and this
  rule is what bounds it. A test pins the set.
- **`whoami` says what exists.** `can` lists every `what` with its door,
  what it does and what it takes; `tools` lists every tool Coast serves.
  `coast_read` with `what: "index"` returns the same.
- **A missing tool is said.** The instructions tell an agent whose list is
  behind to tell the student once how to refresh it.
- **The call log names what was done, not the door**, so the log and the
  07:00 alert read as they always have.

**Not changed.** None of the 23 named tools is renamed or removed; a Claude
holding an older list keeps working with what it has.

**Cost.** One more refresh for every connected student, the last. A general
tool is easier for a model to misuse than a named one; the server's plain
refusals are the guard. `coast_read` adds no query to the tool behind it
(`cards`: 11, pinned).

**Not known.** Whether claude.ai refreshes a list by itself in time, and
whether it also keeps an old copy of the server's instructions.
