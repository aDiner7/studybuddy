---
title: Careers drafts are written at the student's press in Claude
date: 2026-10-03
status: accepted
owner: Ari
---

Amends [The student's agent writes the Careers drafts](2026-10-01-the-students-agent-writes-the-careers-drafts.md),
on when, not who. Ari, 2026-10-03, picking from a ranked list of Careers improvements: "Write it now"
first, Careers still admin-only.

**Context.** The 2026-10-01 decision priced its cost as "a job found in the morning has drafts the next
day": the student's agent wrote only on its nightly run. Since the Coast page lives in the student's own
Claude (PR 30), the page can ask Claude to write, as Run Finn now does for notes and homework.

**Decision.**

1. **A job waiting for the night has a Write it now button in its pane**, on the page in Claude only. On
   Coast's own site it is in the page but hidden, because nothing there can write.
2. **The press stages that job's items at once**: its fit question, past the night's cap of
   postings a night, and once it passed, its tailored resume and answers (`coast_write` `write_job`). The
   page writes each with the student's Claude and files it with the same tool the night uses. The fact
   check on a tailored resume is unchanged.
3. **Run Finn now writes Careers items too**: the page's run kit names the three kinds a job has.

**Unchanged.** The student's agent writes, on the student's plan; Coast's server writes nothing and asks
no model. The student submits. Coast never reads linkedin.com.

**Cost.** A page published before this cannot file a fit answer (`submit_job_fit` was not among its
capabilities): Ari republishes once ("open my Coast dashboard"). Careers stays admin-only.
