---
title: Haiku extracts the syllabus, Jev checks it, and Sonnet is asked only when flagged
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, wanting his Anthropic bill lower: "lets use jev for
syllabus extraction initially only calling sonnet 5.5 if needed". Offered
three ways to do that, he chose "Haiku extracts, Jev checks, Sonnet 5.5 if
flagged", and approved the plan
`00-inbox/2026-10-01-syllabus-extraction-cascade-plan.md`.

**Why not Jev alone.** Jev answers typed questions and writes nothing, so
it cannot produce an extract. TypeSafe's own extraction cascade (its
cookbook, read 2026-10-01) is a cheap model that extracts, Jev checking
each field against the source, and the expensive model only for a flagged
document. This is that.

**The decision.**

1. **Three steps.** Haiku 4.5 extracts with today's prompt into today's
   `SyllabusExtract`. Code and Jev check it. Any flag sends the whole
   syllabus to Sonnet 5.5, whose extract is the one kept. Opus is no longer
   called.
2. **Code checks first.** The evidence rule on the AI-policy sentence, as
   today; every grade weight must be written as a number in the syllabus;
   every key date's day and month must be findable in it; weights must sum
   to 100.
3. **Jev checks what code cannot, on a few lines.** For each grade
   component it is shown the lines around the weight, never the syllabus,
   and asked whether the passage fails to give that component that weight
   (flag at 0.7, TypeSafe's own line). The AI-policy sentence is read as
   before; a different reading, or the same one under 0.85, is a flag.
4. **Dates are code's, not Jev's.** Its limits page says it reads dates as
   text and fails on format differences.
5. **No TypeSafe key, no cascade:** straight to Sonnet 5.5. TypeSafe
   failing escalates; it never fails a night.
6. **Cached extracts stay** until their syllabus changes.
7. **Measured before it is wired.** `python -m coast_server.extract_compare
   <email>` re-extracts every stored syllabus with Haiku, runs the checks,
   and prints each beside the stored extract. It stores nothing. The night
   is wired only if every syllabus where Haiku's weights differ from the
   stored ones was flagged, and fewer than half were flagged at all. If
   only the second fails, the change becomes "Sonnet 5.5 instead of Opus"
   and nothing else. If the first fails, it stops.

**The prices this rests on** (Anthropic's list, dollars per million tokens
in and out, from Anthropic's model table dated 2026-09-25, read
2026-10-01): Opus 5, 5 and 25; Sonnet 5.5, 2 and 10;
Haiku 4.5, 1 and 5. Haiku is half of Sonnet, so the cascade beats Sonnet
alone only when fewer than half escalate, and at best halves it. Sonnet
alone is already 60% under Opus.

**What TypeSafe is sent now.** What it was, and the lines around each
grade weight of a syllabus. Course material, pooled per course, nothing of
a student's. The privacy page says so in the same commit.

**Supersedes.**
- In *Syllabus extraction runs on the server on Ari's API key*
  (2026-09-07): which model, and that it is one call. Still the server,
  still Ari's key, still cached per course.
- In *Jev reads the AI-policy sentence a second time, and only flags*
  (2026-10-01): what TypeSafe is sent grows as above; and once the night is
  wired, a Jev flag on a new extract triggers a second extraction instead
  of only a note. Jev itself still never changes a stored mode.

**What it costs.** The saving is cents a syllabus, once per section per
term. Against it: three models in one extract, and more code in the place
where a silent bug misreads a grade weight.

**Built at this entry:** the checks (`extraction.code_flags`,
`cascade_flags`, `jev.check_component`), `extract_compare.py`, the privacy
sentence. `ensure_extract` is unchanged: the night still calls Opus.
