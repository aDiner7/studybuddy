---
title: Jev reads the posting, and the writer judges the fit and reviews its own draft
date: 2026-10-15
status: accepted
owner: Ari
---

Ari, 2026-10-15, after trying the open-source ai-job-search framework
(MadsLorentzen/ai-job-search) on two real internship postings: "this works well
but is slow, can we pull out the best parts of this and what we currently have
built for LinkedIn and combine, also can we implement Jev (TypeSafe) to speed
the process up". Asked four questions, he chose: Jev judges fit; the resume
stays off TypeSafe; a cover letter (kept as it is: written when the posting
asks); and one metered Jev call to measure cost before any more.

**Supersedes** the fit half of
`2026-10-01-the-students-agent-answers-the-resume-checklist-and-the-fit.md`
while TypeSafe's key is set. Without the key the agent's job_fit item is
unchanged. The checklist half stands.

**The decision.**

1. **Jev reads each full posting at once**, on the server, when a posting
   arrives (board, paste, the agent's find, Write it now) and at night: four
   Nouls over the posting, the search and the three words of
   `scorer.sponsorship` (graduation date accepted, sponsorship, degree,
   citizens or clearance only). Asked side by side; seconds, not a night.
   Stored where the agent's second cut was, under `jev-latest/cut-v1`, whose
   version does not include the resume: a new resume does not ask again.
2. **What the posting asks for is picked by Jev, compared at home.** Code
   proposes candidate terms from the posting's requirement lines (list items
   and technical-looking words, at most 30); in the same request Jev says
   which the posting asks of an applicant (one Noul each: "select instead of
   generate"). Coast compares those with the resume on its own side, and
   what the resume lacks is the `missing` list `check_facts` refuses a draft
   for claiming, as the agent's cut supplied before. A code-only list was
   tried and refused honest drafts ("AI", "Backend" on Harvey's posting).
3. **The resume never goes to TypeSafe**, as before. So Jev settles only what
   a posting and a search can: what needs the resume (the match, a GPA floor,
   a previous internship it requires) is judged by the writer, in the
   tailored resume's brief, which may decline the job through report_run's
   skipped map with its reason. Two agent items a job become one.
4. **Citizens only is a doubt, never a hide**, for a student authorised to
   work: they may be a permanent resident. For one who needs sponsorship the
   sponsorship question already rules it out.
5. **The writer reviews its own draft before handing it in**: the
   drafter-reviewer pass from ai-job-search, in the same item so it costs no
   second run. Read as the hiring manager would; cut what the resume does not
   support or overstates; submit only the revision. `check_facts` stays the
   hard check.
6. **A tailored resume set at more than one page is refused** at submit, by
   page count, so the agent cuts it in the same run.

**After Codex's first pass (2026-10-15, six P2s):** the eligibility read is
in both the resume and the answers brief; Write it anyway reaches the writer
as the student's word, not a doubt to judge again; a late agent answer never
replaces Jev's reading; one failed request loses only its own posting, and a
queued fit question is taken back only for a posting Jev read; requirement lists under a heading are read; the `missing`
list is restored as above. Switching the key on or off still changes the
first sort's version (as it did before this change); the key is set on Fly,
so this deploy does not switch it.

**What it costs.** Each posting is one TypeSafe request (about 12,000
characters of posting at most). A job_fit question still queued when the key
is set is taken back; one the agent has claimed is still answered. Stored agent
cuts are read again by Jev once, because the version changed.

**Not taken from ai-job-search**: board scraping, the Danish boards, the HTML
and Notion dashboards. Interview prep, outcomes, follow-ups, Greenhouse/Lever/Ashby
postings and the asked-for cover letter were already in Coast.
