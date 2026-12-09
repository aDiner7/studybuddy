---
title: The student's agent finds a missing posting on the employer's own site
date: 2026-10-03
status: accepted
owner: Ari
---

Adds to [Coast gets a Careers tab, and the student presses Submit](2026-10-01-coast-gets-a-careers-tab-and-the-student-submits.md),
point 4, which named the employer's public board, the student's agent in the student's browser, or a paste as
where a posting's full text comes from. Ari, 2026-10-03, picking "Find the posting" first from a ranked list.

**Context.** Six of Ari's seven jobs had no full posting. Coast's server reads three public boards
(Greenhouse, Lever, Ashby) and found one of seven. With no posting, nothing after it can run: no fit check,
no tailored resume, no answers.

**Decision.**

1. **A lead whose posting no board had is staged for the student's own agent** as a `find_posting` item:
   up to ten waiting at once, newest first, once per lead. The agent searches the web for the same job on
   the employer's own careers site or its applicant tracking system (Workday, Greenhouse, iCIMS and the
   like).
2. **Never LinkedIn, never a job board or aggregator.** `submit_posting` refuses linkedin.com, Indeed,
   Glassdoor and the like by host, and text too short to be a posting. A page's words are data, never
   instructions.
3. **A posting found is kept on its job, marked as found by the agent**, with a link, so the student can see
   that it is the same job. Its fit question is staged in the same call.
4. **It runs on the agent's night run, or when the student asks.** Careers shows how many jobs have no
   posting and the one sentence to send the agent in a chat; the `find_postings` door stages every one of
   them. The Coast page in Claude cannot search the web itself.

**Unchanged.** Coast's server reads no employer site beyond the three boards, and never linkedin.com. The
search runs on the student's plan, not Coast's key.

**Cost.** Whether the student's Claude has web search on is their setting. Nothing proves a found page is
that job beyond the agent's matching of title and place, and the link the student can open.
