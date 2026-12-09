---
title: "Lecture material: detection automated, generation in-session"
date: 2026-08-28
status: accepted
owner: Ari
---


**Requested:** weekly slide scan → notes → emailed cliff notes + quiz → homework
notification with Claude starting the work.

**Split by what can honestly be automated:**

| piece | decision |
|---|---|
| detect new slides | **automated** — `materials.py`, no LLM needed |
| download + extract text | **automated** — `scripts/weekly_prep.py --fetch` |
| notes / cliff notes / quiz | **in-session** — Claude Code reads the staged text |
| homework | **context briefing only**, not drafted work |

**Why generation stays in-session.** It needs an LLM running unattended, which
needs an Anthropic API key at roughly $15–40/month for this volume. Ari chose the
zero-cost path, consistent with the existing syllabus-extraction decision and
with the objective: a tool whose purpose is to cost less than it saves should not
acquire a subscription to summarise slides. The job finds and stages the material;
a weekly session turns it into notes.

**Why homework is a briefing, not a draft.** Of 12 extracted courses, **3 are
CHECK** with explicit prohibitions and **7 are UNKNOWN**, which decision #4 reads
as CHECK. Only PHY-1021 is FULL (with a mandatory citation) and MAT-1412 ASSIST.
COM-1320 states "DO NOT USE ANY AI ASSISTANTS OR ANYTHING OF THE SORT ON
ASSIGNMENTS"; both CS courses run Stanford-built code-similarity detection with a
stated penalty of committee referral plus a full letter-grade reduction.

So the tool assembles the prompt, relevant slides, syllabus policy, deadline and
`conditional_grade_swing` into a briefing — the difference between "your homework
is done" and "here is everything you need to do it fast". That keeps nearly all
the time saving without putting the grade at risk, which is the whole objective.

**Detection details.** Material is a `.pdf/.pptx/.ppt/.key/.docx` whose name is
not admin (`syllab|roster|rubric|logo|...`), excluding locked and empty-url files
for the same reason as syllabus sourcing. Files are collected via the Files tab
then modules, because some courses deny Files with 403 while serving the same
deck through a module.

**A re-uploaded file gets a new Canvas id and IS reported again** — deliberate,
since the content may have been revised and a silent skip would hide a corrected
deck.

**Verified against real decks:** 79 items classified as lecture material across
COM-1310 and COM-1320, correctly bucketed by week, with 4 images excluded.
Current courses have none yet.
