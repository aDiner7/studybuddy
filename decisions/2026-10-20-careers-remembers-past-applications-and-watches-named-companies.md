---
title: Careers remembers past applications and watches the companies a student names
date: 2026-10-20
status: accepted
owner: Ari
---

Ari, 2026-10-20, after the research on Perplexity Computer's job applications (it drafts, tracks, remembers past
applications and watches for postings; nothing official says it submits): "build the remember past applications
and watch postings features". He chose the recommended answer to each question and approved the plan
(`00-inbox/2026-10-20-careers-remembers-and-watches-plan.md`).

**The decision.**

1. **A new application is written against what the student already sent the same company.** Each staged
   resume and answers brief carries `history`: up to three earlier sent applications at that company
   (`boards.key`, so "Acme Capital Inc." is "Acme Capital"), newest first, each its role, the day it was sent and
   the employer's newest answer (the student's mark over the agent's), and the newest one's answers, at most
   3,000 characters. The rule: stay consistent, contradict nothing sent before, copy nothing word for word. A
   job's record on Careers says "Applied here before: role, date, status".
2. **The companies a student names are watched.** Before the night's sweep reads its boards it looks for the
   public board of each named company Coast does not know yet, in an order shuffled each night, through `careers_named_companies()` (0134, names
   only, never who named them), at most 100 a night in a quarter of the sweep's time. A board found is read the
   same night and every night after, an empty Greenhouse, Lever or Ashby board included; a company found to keep none is asked again after 30 days; one whose
   vendors could not answer is asked the next night. Workday is still never guessed. This is the slice the
   decision of 2026-10-11 left for later.
3. **The student hears of strong new matches through their own agent.** `careers_whoami` hands `new_matches`:
   up to five jobs from the last week that passed both checks, that the student has not been told of, and that
   are not sent, closed, said No to or answered, the named companies first. The agent tells a student who is in
   the conversation and marks each one `told` (`careers_mark`); in a run alone it says nothing. The Jobs page
   shows "New since you last looked" until the student presses Got it; fetching the page marks nothing. "Passed"
   is staging's own rule (`careers.passed`): a cut of the present search, resume and posting. Told is kept per job (`job_leads.told_at`,
   0134), so a match past the five shown is still new (Codex, 2026-10-20). Read in whoami's own state
   statement: no query of its own.

**Not done.** No email or push. The main Coast connector's whoami does not carry new matches (it has no
`careers_mark`). No answers reused across companies. The student still presses Submit (decision 2026-10-01).

**What it costs.** One statement more when applications are staged. Up to about 1,500 board requests on a night
with 100 new named companies, and none once they are known.
