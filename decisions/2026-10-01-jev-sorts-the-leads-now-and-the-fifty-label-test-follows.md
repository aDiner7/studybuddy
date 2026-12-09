---
title: Jev sorts the leads now, and the fifty-label test follows
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, once the Jev adapter had answered a first live call:
"commit it, replace hiaku".

This supersedes two parts of *Jev scores job postings on the server, and
Haiku stands behind it* (2026-10-01): the order of its test, and the reach
of its item 2.

**The decision.**

1. **Jev is the first sort from now, wherever its key is set.** With
   `TYPESAFE_API_KEY` in the environment the lead-level cut (kind of role,
   field, place) is Jev's, in the web process and at night. Without the key
   it is Haiku 4.5, as before. Nothing else selects between them.
2. **The fifty-label test comes after, not before.** It still decides: if
   Jev agrees with Ari's labels less often than Haiku on the same fifty
   leads, the key is removed, Haiku sorts again, and this entry is
   superseded. `python -m coast_server.scorer_compare <email>` asks both
   afresh and prints the two counts.
3. **Jev makes the first cut only.** It returns probabilities over fixed
   options and writes nothing, so it cannot name the skills a posting asks
   for that a resume lacks, or say what a resume is missing. The second cut
   and the resume check stay Haiku's whatever the test says. Item 2 of the
   earlier decision gave Jev all three; that was written before its docs
   were read.
4. **TypeSafe is never sent a resume.** It gets the search as the student
   described it, without work authorisation or target companies, and each
   job's title, company, place and the opening lines of a pasted posting.
5. **The privacy page names TypeSafe in the same commit**, and says the
   resume does not go to it. Careers is still offered to admins only.

**What it costs.** Leads are sorted by a model nobody has yet checked
against a human label; a wrong hide costs a job the student wanted, which
is why hidden leads stay reachable and why the test is still owed. Every
lead already sorted by Haiku is sorted again once under Jev, because the
sorter's version is part of the lead's. One request a lead instead of one
a batch: 25 leads are about 17,000 input tokens, under a tenth of a cent
at list price, measured on three invented jobs and multiplied.
