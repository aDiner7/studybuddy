---
title: The night asks Jev for the second reading of the AI-policy sentence
date: 2026-10-02
status: accepted
owner: Ari
---

Ari, 2026-10-02: "turn on the ai policy second reading".

This settles what *Jev reads the AI-policy sentence a second time, and only
flags* (2026-10-01) left under "Not decided": whether the night asks. Its
items 1 to 3, 5 and 6 stand as written.

**The gate (its item 4) was met.** `policy_compare --all` ran on Fly on
2026-10-01 over the 14 courses that state a policy. Jev agreed with the
stored mode on 12. Of the two it disagreed on, one is a likely real misread
(MAT-1412, stored ASSIST, "the use of AI for homework although allowed, it
is not recommended", Jev FULL 0.90) and one is a false alarm (FYWR-1020,
stored CHECK, Jev FULL 0.80). One real catch, one false alarm.

**The decision.**

1. **A newly extracted syllabus is read again.** In
   `extraction.ensure_extract`, after the evidence rule, when the mode is
   not UNKNOWN, a sentence survived, and `scorer.JEV` is set.
2. **Two things are a flag:** Jev choosing another option (the three modes,
   or "not about AI use"), and Jev choosing the same mode under 0.85
   (`POLICY_SURE`). The line comes from the same run: it marks the four
   debatable sentences of the 14 and none of the ten plain prohibitions.
3. **The flag is one line in the extract's flags**, naming Jev's reading,
   its probability and the extract's mode. It goes where flags already go:
   the stored extract and the agent's `get_courses`. The mode and the quote
   are not touched.
4. **A cache hit asks nobody.** The 14 extracts already stored are not read
   again and carry no flag, MAT-1412 among them, until their syllabus text
   changes.
5. **No key, a failed request, or a reply of the wrong shape: no flag.**
   The extract is stored as it would have been.

**Not decided.** Showing a flag to the student on a page, or counting flags
in the 07:00 alert. Reading the stored extracts again. What to do about
MAT-1412's stored mode.

**What it costs.** One request to TypeSafe per newly extracted syllabus
that states a policy, a fraction of a hundredth of a cent. On this sample
about two flags in seven stated policies, half of them on sentences that
were read correctly; each sends an agent, or Ari, to re-read a sentence.
Fourteen courses is a small sample for the 0.85 line.
