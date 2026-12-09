---
title: "The connector path is a test; the server's own way stays"
date: 2026-10-02
status: accepted
owner: Ari
---

# The connector path is a test; the server's own way stays

Ari, 2026-10-02 evening: running everything from the student's own Claude
through the connector, on the student's own subscription, is an experiment to
see whether it can work. It is not a commitment, and it may not work.

Until Ari decides otherwise:

- The server's own model calls stay, and so do their keys
  (`ANTHROPIC_API_KEY`, `TYPESAFE_API_KEY`). The server no longer holding a
  model key (`00-inbox/2026-10-02-no-model-key-on-the-server-plan.md`,
  branch `feat/no-model-on-server`) is paused, not merged.
- Anything built for the connector path is added beside the current way,
  never in its place.
- Supersedes [The student's agent sorts the job leads; nothing on the server
  does](2026-10-02-the-students-agent-sorts-the-job-leads.md): Jev's and
  Haiku's lead sorting, the night's sorting step, sorting on arrival and
  `scorer_compare.py` are restored, and the privacy policy says three
  exceptions again. The agent's `leads_to_sort` / `sort_leads` doors are
  taken out with it, because both sorters writing the same leads needs a rule
  for which one wins. That rule is a decision of its own. The doors' code is at
  916504c for when it is made.
- The syllabus readings (S2, S3) stay. The server still reads every syllabus,
  and that reading is the fallback; a student's own agent's reading is added
  on top.
