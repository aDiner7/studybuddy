---
title: Careers has Applications, People and Companies tabs
date: 2026-10-20
status: accepted
owner: Ari
---

Ari, 2026-10-20, after the focus queue went live: "now build the people and companies tabs, we also need a tab to
track sent applications and their status". This takes up what `2026-10-20-careers-is-a-focus-queue.md` left
undecided, and changes nothing it decided.

## What is decided

1. **Four tabs under the Careers heading**: Jobs (`/careers`), Applications (`/careers/applications`), People
   (`/careers/people`), Companies (`/careers/companies`). Each is drawn as Jobs is: a pipeline bar, a queue in groups,
   a record beside it, J and K. Admin only, as Careers is; drawn on Coast's own site, not in Claude.
2. **Applications** are the jobs marked sent, grouped Offer, Interview, Assessment, Waiting, Rejected. The status is
   the newest answer Coast holds: what the agent read in the student's mail, or what the student said. **The student
   sets it on the page** (`POST /careers/outcome`), kept as their own mark (`careers_mcp._outcome`, by the student),
   which wins over the agent's; Waiting takes their word back. Setting Interview or Offer stages the prep or the offer
   review as the student's word in the chat does. The record shows what came back, when, from whom, the interview
   time and who with, the interview emails, and the people at that company.
3. **People** are the hiring managers and recruiters the agent found (Ari's choice: not the uploaded connections),
   grouped by where the student's message stands: Message to send, Waiting for a reply, Replied, Not written to,
   Stopped. A LinkedIn message carries its text, Copy and I sent it, as on Jobs.
4. **Companies** are every company with a job, a person or a note: its jobs, its people, the agent's note with its
   sources, and the student's own connections who work there.
5. Nothing new is stored: no migration. Each tab's reads are pinned in `tests/server/test_careers_tabs.py`.

Not decided here: editing or deleting a person or a company from the page.
