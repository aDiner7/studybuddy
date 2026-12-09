---
title: Jev reads the AI-policy sentence a second time, and only flags
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, on the plan
`00-inbox/2026-10-01-ai-policy-second-opinion-plan.md`: "approved".

**The gap.** Syllabus extraction asks one model for a course's AI-policy
mode and the sentence it came from, and `verify_quote` proves the sentence
is in the syllabus, whole, with its governing clause. Nothing checks that
the model read the sentence correctly: a real sentence that prohibits AI,
labelled FULL, passes every rule. That mode is quoted at the top of every
staged homework item.

**The decision.**

1. **Jev is given the one sentence, and nothing else of the syllabus.** The
   state is `{"sentence": ai_policy_quote}`. Its own limits page says long,
   mostly irrelevant state lowers its accuracy, and the sentence already
   carries its governing clause.
2. **One Choice of four:** FULL, ASSIST, CHECK, or not about AI use.
3. **Jev flags and never changes the mode.** A disagreement becomes a line
   in the extract's flags naming both readings. The stored mode and quote
   stay as the extract and the evidence rule left them. Jev's docs say it
   does not treat hostile text as hostile, so it must not be able to move a
   course to FULL or away from it.
4. **Measured before it is wired.** `python -m coast_server.policy_compare
   <email>` asks Jev about an admin's own courses and prints where it
   disagrees with the stored mode; it stores nothing. The night asks Jev
   only if Ari, reading that printout, finds Jev agreeing everywhere or
   catching a real misread, with at most one false alarm.
5. **TypeSafe being down costs nothing.** In the night a failed request
   leaves the extract stored as it is today, unflagged.
6. **The privacy page says so in the same commit.**

**What TypeSafe is sent now.** What clause 4 of *Jev sorts the leads now,
and the fifty-label test follows* (2026-10-01) lists, and one thing more:
the AI-policy sentence of a course's syllabus. That is course material,
pooled per course and shared by a section; it carries nothing of the
student's. Still never a resume.

**Supersedes**, for that one sentence only: clause 4 of *Jev sorts the
leads now, and the fifty-label test follows* (2026-10-01), which listed
what TypeSafe is sent, and clause 6 of *Jev scores job postings on the
server, and Haiku stands behind it* (2026-10-01), "no Canvas data".

**Not decided.** Whether the night asks (item 4's gate). Where a flag is
seen beyond the data and the agent's `get_courses`. A policy the first
model missed altogether, which would need Jev to scan the whole syllabus.

**What it costs.** A third kind of text going to a vendor in early access.
A wrong flag sends someone to re-read a sentence that was fine. How often
the first model misreads a sentence is not known; if the comparison shows
it does not, the wiring is not built.

**Built at this entry:** `jev.read_policy`, `policy_compare.py`, the
privacy sentence. No real call has been made.
