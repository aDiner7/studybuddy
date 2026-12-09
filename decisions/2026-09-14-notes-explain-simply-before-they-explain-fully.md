---
title: Notes explain simply before they explain fully
date: 2026-09-14
status: accepted
owner: Ari
---

Ari, 2026-09-14, on the ELI5 skill (github.com/DreambigOu/ELI5): it might
explain things more simply than Coast does.

**What ELI5 is.** A 116-line Claude Code skill and nothing else: no code,
no diagram output, one audience-picking table and a set of language rules.
Its structure (one-sentence what, an analogy, layered detail, a "so what")
is written for one reading by one audience. Coast's notes are written for
revision (decision 2026-09-13), so that structure is not adopted.

**The decision.** The notes brief keeps its structure and takes ELI5's
language rules. ELI5 states them for its simple audiences and for code
(purpose before mechanism); Coast applies them to every chapter, because a
student meeting a chapter for the first time is that audience.
`NOTES_FORMAT` in `coast_server.staging` now says: one idea per sentence;
no jargon, a short clause explaining a term the first time the prose uses
it even when Key terms lists it; concrete before abstract; purpose before
mechanism; and under every core-idea heading the idea in one sentence, one
sentence of analogy to something the student already knows, then the
mechanism, the worked example and the mistake. The analogy is bounded to a
sentence so the 600 to 1200 word cap still leaves room for the example and
the mistake, which are what the student revises from. `submit_notes` is
unchanged: it still refuses notes without the takeaway, without a
plausible diagram, or with fewer than five quiz questions, and the language
rules are advice in the brief.

**Why not more.** Replacing the format with ELI5's would make a chapter
easier to read once and less useful the night before the exam, which is
hours back into school. Validating sentence length or analogy presence
would be a rule the tool cannot judge well, and a wrong refusal costs a
whole run.

**What it costs.** Chapters staged before this entry keep their old wording
until restaged; `restage_notes` carries the new brief.
