---
title: A company the seed list knows is asked on its seeded board, not guessed
date: 2026-11-10
status: accepted
owner: Ari
---

Ari, 2026-11-10, after weighing Firecrawl's new job tools against Careers: "plan the ATS expansion", then
"Yes, build it".

**What the look found.** A read-only probe of production (`.claude/diag-ats-gaps.py`) showed no student has
named a company, and that of 168 companies in the last 60 days of alerts, 23 had a board on file. Of the top 60
without one, 26 are on the seed list Coast already reads every night (Salesforce, Accenture, Abbott, Amgen on
Workday; 1Password and Clay on Ashby; AECOM on SmartRecruiters). The rest keep their own careers sites (Amazon,
Google, Meta) or a Workday board no name can tell. None is on a vendor Coast does not read, so no vendor is added.

**The decision.** Narrows the 2026-10-20 named-company lookup and the 2026-10-01 posting fetch:

1. `boards.seeded()` maps each seed company's `key` to its first valid board.
2. `careers.fetch_postings` asks a seeded company's board directly when no trusted board is on file, and does so
   even when a past guess recorded the company as keeping none. The board found is remembered as before.
3. `board_feed.learn_named` spends no lookup on a seeded company: the sweep reads its board already, and no
   "keeps none" row is written for it.

**Not done.** No new vendor. No reader for a company's own careers site. A company the alert names differently
from the seed ("Johnson & Johnson Innovative Medicine", seeded as "Johnson & Johnson") is still not matched.
Qualcomm's Workday board (`qualcomm.wd12.External`) was confirmed but is not seeded: the seed is rebuilt from
SimplifyJobs' list, and it had no early-career posting open.

**What it costs.** Nothing per call and no new query: one file read per process, at most one request per seeded
company a night, inside the existing `COMPANIES_A_NIGHT` cap.
