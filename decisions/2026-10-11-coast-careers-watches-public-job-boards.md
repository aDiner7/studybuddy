---
title: Coast Careers watches public job boards and writes a cover letter when asked, for free
date: 2026-10-11
status: accepted
owner: Ari
---

Ari, 2026-10-11, after reading AIApply ($29 a month, plus $49 to $199 for
auto-apply credits): "lets do what ai apply does just as a mcp connector and
charge students 0 dollars". He chose the recommended answer to each question
that followed, and approved the plan
(`00-inbox/2026-10-11-careers-job-feed-and-cover-letters-plan.md`).

**The decision.**

1. **The student still presses Submit.** Coast and the student's agent fill
   the form and stop (decision 2026-10-01, the agent fills and the student
   submits). Nothing applies on its own.
2. **Coast watches public job boards.** Once a night (01:00 campus time,
   before the first night) it reads each watched board on Greenhouse,
   Lever and Ashby, at their public JSON addresses, no other host. It keeps
   the postings whose titles name an internship or a new-grad job. The
   watched boards are:
   - a seed list of companies whose internships appear in SimplifyJobs'
     public internship list on GitHub;
   - every board `job_boards` already knows from students' alert leads.
3. **Only facts are taken from the seed list.** It has no licence, so Coast
   keeps the vendor, the board's slug and the company's name, and copies no
   listing. It is a committed file (`src/coast_server/board_seed.json`),
   rebuilt by hand with `scripts/board_seed.py`, not fetched each week. That
   is simpler than the plan's weekly refresh and makes no 12 MB request a
   week.
4. **A rule-based filter comes before any model.** A posting becomes a lead
   for a student only when its title names a kind of job they look for, and
   its place is one they named, says remote, or says nothing
   (`scorer.early`).
5. **There are caps.** A student takes at most 20 board leads a day and 300
   a calendar month. The companies they named come first. From there a
   board lead takes the alert lead's path (the first cut, the fit, the
   pack, the fill), so the Jev first cut's bill has a ceiling. A board lead
   nobody acted on goes after 30 days, as an alert lead does.
6. **A posting that asks for a cover letter gets one.** It is written in
   the job's answers under `## Cover letter`, at most 250 words, stating
   only what the student confirmed. It is served alone at
   `/work/<id>/letter.pdf` with no "Coast draft" line, and the fill
   attaches it.
7. **It costs the student nothing.** The writing is the student's own
   agent's. The board reads are free public endpoints.

**Not done here.** The student's dream companies
(`careers_plan.companies`) are not watched yet. Reading every student's list
in one sweep needs a cross-student database function. Today, a named company
is preferred only when its board is already watched. Watching dream
companies is the next slice if wanted.

**What it costs.** About 1,000 board reads a night, eight at a time, on the
worker. Up to 300 Jev first-cut calls a student a month, against the
alert-only volume before.
