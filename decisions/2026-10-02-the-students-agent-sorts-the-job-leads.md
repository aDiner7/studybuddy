---
title: "The student's agent sorts the job leads; nothing on the server does"
date: 2026-10-02
status: accepted
owner: Ari
---

# The student's agent sorts the job leads

Ari, 2026-10-02, approving step 4 of the plan to put no model key on the
server (`00-inbox/2026-10-02-no-model-key-on-the-server-plan.md`), slice S1.

Supersedes [Jev scores job postings on the server, and Haiku stands behind it](2026-10-01-jev-scores-job-postings-on-the-server.md)
for the first sort, and the arrival sorting in [Jev sorts the leads now](2026-10-01-jev-sorts-the-leads-now-and-the-fifty-label-test-follows.md).

**Decision.**

- **The first sort is the student's own agent's.** `coast_read` with `what:
  "leads_to_sort"` gives the leads not yet sorted against the present
  search, newest first, up to 200, with the same three questions Jev and
  Haiku answered (`scorer.SORT_ASKS`). `coast_write` with `what:
  "sort_leads"` takes the answers, each lead once by its key, checked by
  `scorer.LeadSort`. Coast works out the band with the rules it had
  (`scorer.verdict`).
- **Whole or not at all, and undoable.** An answer with a lead twice, or a
  key that is not the student's, stores none of it. A lead sorted again is
  sorted anew, so a sort can be put right: that is what keeps it inside
  `coast_write`'s rule of small, undoable things.
- **Nothing on the server sorts a lead.** `careers.score_new`,
  `score_on_arrival`, the night's sorting step, `scorer.score_leads`,
  `haiku_leads`, Jev's lead questions and `scorer_compare.py` are deleted.
  A report or a paste waits for the agent's next run.
- **A lead sorted by Jev or Haiku is sorted again once**: the version is
  now `agent/sort-v1`. Careers is admin-only today, so this is Ari's leads.
- **The privacy policy says so**: two exceptions now, not three; job leads
  go to no model of Coast's.

**Not changed.** Jev still reads the AI-policy sentence of a syllabus
(`scorer.JEV`, `jev.read_policy`) until the slice that removes it. The
second cut and the resume checklist were already the agent's.

**Cost.** `leads_to_sort` 3 queries and `sort_leads` 4, the same for one
lead as for sixty (`tests/server/test_careers.py`). A student whose agent
does not run has unsorted leads, shown last and said to be unsorted.
