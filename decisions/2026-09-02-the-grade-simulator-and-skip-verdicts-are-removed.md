---
title: "The grade simulator and skip verdicts are removed"
date: 2026-09-02
status: accepted
owner: Ari
---

Ari removed the leverage engine, shadow mode, and every SKIP verdict from the
tool. Deleted: `leverage.py`, `shadow.py`, `scripts/shadow_run.py`,
`scripts/capture_corpus.py`, and their tests. The dashboard's Status tab no
longer shows a shadow-weeks gate, and the sweep no longer runs a shadow stage.

**Why.** Ranking what to skip was the only feature that could cost a grade, it
needed three clean shadow weeks before it could say anything, and Ari decided
the tool's value is elsewhere: the calendar, the notes, the drafts, and the one
page before class. Supersedes *Shadow mode is a hard gate on SKIP verdicts*
(2026-08-27) and *The leverage engine rewritten and validated* (2026-08-28) by
removing what they gated.

**What stays.** `grading.py`, because the syllabus extractor and the study
planner need Canvas's real weights and drop rules. The published Canvas facts
in CLAUDE.md move under a *Grading maths* heading.

**Also.** Granola is no longer part of the pipeline. Lecture recordings come
from the phone and are transcribed locally; the time-based matcher in
`lectures.py` files them under the right course and keeps its behaviour, with
the Granola wording removed.
