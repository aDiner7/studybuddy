---
title: "RETRACTION: highest term id is wrong; YU runs parallel terms"
date: 2026-08-28
status: accepted
owner: Ari
---


**Retracts the 2026-08-27 decision "select the highest `term.id`".** That rule
was an observed convention, and building the watch immediately falsified it.

**What happened:** a new enrollment appeared in term **512, "Zman Stav (Fall)
2026"**. Being the highest id, it won — and the filter returned *one* course,
silently dropping both Fall 2026 courses in term 511, including PHY-1021, which
we had just put on the calendar. The registration-count warning fired correctly
("term 512 has 1 course but term 511 has 2"), which is the only reason this was
caught rather than quietly wrong.

**The real structure:** YU runs **two term tracks concurrently**, a general term
and its Jewish-studies counterpart:

| general | Jewish studies | period |
|---|---|---|
| 402 Fall 2025 | 403 Zman Stav (Fall) 2025 | both fall '25 |
| 506 Spring 2026 | 507 Zman Aviv (Spring) 2026 | both spring '26 |
| 511 Fall 2026 | 512 Zman Stav (Fall) 2026 | both now |

The pairing was visible in the very first term dump on 2026-08-27 and I read it
as a sequence instead of two tracks.

**Decision:** select by **(SEASON, YEAR) parsed from the term name**, not by id.
`season_year()` reads both "Fall 2026" and "Zman Stav (Fall) 2026" as
`("FALL", 2026)` — the Zman terms conveniently name their season in parentheses.
Selection takes the highest-id term as an anchor, then includes every term
sharing its season and year.

**Fallbacks preserved:** an unparseable term name degrades to the old
highest-id behaviour rather than crashing, `CANVAS_TERM_ID` still pins a single
term exactly, and the Default Term is still excluded. Live result: 3 courses —
POL-1301 and PHY-1021 (511) plus JTH-1022 (512).

**Lesson worth keeping:** the guard that caught this was a warning I added
because the heuristic was admittedly unproven. Instrumenting a guess is what
made the guess falsifiable.
