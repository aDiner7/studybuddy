---
title: Coast Careers uses the student's own Cosign, read only, through their own Claude
date: 2026-10-24
status: accepted
owner: Ari
---

Ari, 2026-10-24, after a deep dive on Cosign (a16z's free, invite-based
reputation network for startups, launched 2026-09-25). He approved the plan
`00-inbox/2026-10-24-careers-uses-the-students-cosign-plan.md` as written,
with the recommended answers to its open questions, and asked for K1 to be
built.

**The decision.**

1. **The student's own account.** Each student connects Cosign's MCP
   (`https://api.cosign.co/mcp`) in their own Claude, read only
   (`member:read`). Coast holds no Cosign credential and makes no Cosign
   request. Cosign's terms ban scraping (§1(f)(10)), copying or
   redistributing its data (§1(f)(4)) and commercial use (§1(f)(12)), so
   Coast's server reading the public REST API, scraping, or Coast's own OAuth
   client were all ruled out.
2. **Read only.** The agent never cosigns, sends a private signal, sends a
   connection request, saves a job or makes a list in Cosign.
3. **Jobs by the employer's link, then like any lead.** A job found on
   Cosign comes in through `submit_job_leads` with the employer's own posting
   link, never Cosign's copy. From there it is any lead: Coast looks for the
   company's public board by its name, and a board it finds is kept in
   `job_boards` and swept nightly for every student, the same as for a lead
   from an alert email (Ari, 2026-10-24, after Codex pass 1). What is shared is the
   company's name and the employer's own board, never anything Cosign holds.
4. **People by their own page first.** A person comes in through
   `submit_people`, citing their own public page where there is one, and a
   cosign.co profile otherwise (open question 2, answered yes). The agent
   never quotes a cosign or says who cosigned them, and cosigns do not rank
   anyone.
5. **This week only.** The student's Cosign AI-tool budget (60 a day) goes
   only on this week's companies and one ask a run for jobs that fit.
6. **Offered once, to startup or tech searches, in Claude only.** The agent
   judges this from the saved search (open question 4). ChatGPT waits until
   someone checks it can connect Cosign's OAuth MCP (open question 3).
   Because Cosign joins by invitation or application, the offer says the
   student may have to apply first (open question 5).

**What it costs.** Coast keeping jobs and people found through a student's
Cosign is close to what §1(f)(4) forbids. Items 3 and 4 make the employer's
or the person's own page the source, which shrinks that but does not remove
it. Item 3's shared board adds a little to it: the fact that a company is
hiring reached every student through one student's Cosign. The risk falls on
Coast more than on the student. Ari asks Cosign for written permission (plan
K0). A no takes this out.
