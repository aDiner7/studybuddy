---
title: "Every chapter is its own doc"
date: 2026-09-02
status: accepted
owner: Ari
---

One chapter, one note, one notes Doc, one quiz Doc — even when several
chapters land in the same week.

**What happened.** ECO-1010 Chapter 1 was posted as a one-page handout beside
the full Chapter 2 deck. The sweep followed the task prompt's rule that "one
week of one course is ONE entry" and folded Chapter 1 into the Chapter 2 note,
subtitled "Chapter 2, with Chapter 1 basics". The content was there; nothing
carried the Chapter 1 name, so when Ari looked for Econ Chapter 1 the tool
appeared to have skipped it.

**The rule now.** A chapter Ari would look for by name gets a Doc with that
name. The task prompt (`~/.claude/scheduled-tasks/canvas-homework-draft`)
says so in step 3 and tells the task to pass `--also` for the second and
later chapters of a week. `add_note.py` already supported that flag for
twice-weekly courses; it now carries chapters too.

**What did not change.** `pending_notes.py` still gates per source file, not
per week or per chapter, so a chapter whose files are all named in some
note's `Source deck:` line is still done. Handouts and practice sets travel
with the chapter they belong to. Rewriting a chapter still reuses the
existing title, so the dashboard does not show it twice.

**Cost.** More Docs, and a short chapter makes a short Doc. That is the point:
a Doc is a place to look, and a thin one that exists beats a thorough one
filed under the wrong name.

**Enforced in code, same day.** `scripts/add_note.py` refuses a `--source`
that names two chapter numbers and says which to split. Ari's instruction:
"this must be a rule that every chapter automatically gets its own doc
created." A prompt line is advice; the exit code is the rule.
