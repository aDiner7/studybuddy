---
title: Syllabus extraction stays on Opus
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, after three measured runs of `extract_compare` on the 17
syllabi Coast holds an extract of, and offered "leave it" or "swap":
"leave it".

**What was measured** (Fly v351 and v353; prices from Anthropic's model
table dated 2026-09-25).

- **Haiku 4.5, then the checks, then Sonnet 5.5 on a flag.** 12 of 17
  flagged, so the cascade costs more than Sonnet alone ($0.34 against $0.28
  for those tokens). Haiku's AI-policy quote failed the evidence rule on
  five, it left key dates undated or unplaceable on six, and on syllabi no
  check flagged it found far fewer key dates than the stored extract
  (PSY-1010, 3 of 22). The checks test what an extract says, not what it
  leaves out.
- **Sonnet 5.5 at its default effort.** $0.51 for the 17, about three cents
  a syllabus, against at least $1.27 for the same tokens on Opus. Weights
  the same on 15; the other two are not plain errors (ENG-2841 a finer
  split that still sums to 100; POL-1101 graded in points, components left
  empty as the prompt says). Key dates short of the stored extract on six.
- **Sonnet 5.5 at low effort.** $0.35, and it drops dates wholesale
  (PHY-1021, 0 of 28) and misread one policy.

Nobody read the syllabi by hand, so where the stored extract has more key
dates it may be over-listing. The three runs cost about a dollar.

**The decision.** The night's extraction is unchanged: `claude-opus-5`, one
call per distinct syllabus text per course. The saving on offer was about
four cents a syllabus, once per section per term, and it came with fewer
key dates on a third of them. Deadlines are what Coast is for.

**Supersedes** *Haiku extracts the syllabus, Jev checks it, and Sonnet is
asked only when flagged* (2026-10-01): its gate (item 7) was not met and
its fallback, Sonnet instead of Opus, was declined. Items 1 to 6 are not
built and will not be on this evidence.

**What stays.** `extract_compare.py` and the checks it uses
(`extraction.code_flags`, `cascade_flags`, `jev.check_component`), as the
way to measure a model against the stored extracts again; nothing in the
night calls them. The privacy page's sentence on the lines around a grade
weight stays true of that script and of nothing else.

**Worth keeping from the runs.** Jev's reading of the AI-policy sentence
flagged both policy misreads the cheaper runs made (BUS-1010 read as ASSIST
where the sentence is a ban; IDS-3950 read as FULL from an assignment's
description). Whether the night asks Jev for that reading is still the open
gate of *Jev reads the AI-policy sentence a second time, and only flags*.
