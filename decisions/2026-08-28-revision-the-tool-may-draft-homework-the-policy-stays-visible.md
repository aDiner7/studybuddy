---
title: "REVISION: the tool may draft homework; the policy stays visible"
date: 2026-08-28
status: accepted
owner: Ari
---


**Revises `CLAUDE.md` decision #4**, which read "never generate submittable work
for a course in CHECK mode."

The conflict was raised once: 3 of 12 extracted courses are CHECK with explicit
prohibitions, 7 are UNKNOWN (read as CHECK), and both CS courses run
code-similarity detection with a stated penalty of committee referral plus a full
letter-grade reduction. Ari reaffirmed the request. It is his coursework and his
call, so the rule is updated rather than quietly contradicted — leaving a
decision file saying the opposite of what the tool does is exactly the failure
mode this project keeps trying to avoid.

**What did not change:** `assignment_brief()` renders the course's AI policy,
quoted, at the **top** of every staged assignment, above the prompt. The rule
that applies is visible at the moment the work is produced, not buried in
`data/extracts/`. A FULL policy that requires citation says so explicitly.

**What was built:**

- `homework.py` — `assignment_brief()` assembles the prompt (HTML stripped, with
  punctuation spacing repaired), the local deadline, what the assignment is
  worth, the AI policy, and the lecture material from the weeks before the due
  date. `relevant_material()` excludes anything posted *after* the deadline,
  since it cannot be what the assignment is about.
- `scripts/homework_prep.py` — writes `data/drafts/<COURSE>-<id>.md` for each new
  assignment, exiting 10 when something is staged.

**Drafting itself stays in-session**, for the same reason as everything else:
unattended generation needs an Anthropic API key. "Started before I get to it" is
therefore *staged* before he gets to it, and drafted in a session that begins
from a complete brief rather than a blank page. It upgrades to fully automatic
the day a key exists — `assignment_brief()` is the prompt either way.

**`data/drafts/` is gitignored** — it will contain his coursework.

**Verified on a real assignment** (COM-1320 MIDTERM): the deadline rendered as
2026-03-19 16:30 local from `20:30Z`, worth 100 points, with the CHECK policy
quoted at the top.
