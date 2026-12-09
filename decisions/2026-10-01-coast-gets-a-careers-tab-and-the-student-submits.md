---
title: Coast gets a Careers tab, and the student presses Submit
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, pointing at `career-ops-hq/career-ops`: "i want to add a
feature for users to automatically critique/improve resumes, scout LinkedIn
for jobs/internships and automatically apply". Asked the same day which
version, where the jobs come from and where it lives, he chose: "Stage it,
student submits", "LinkedIn alert emails" and "A Careers tab in hosted
Coast". Then: "yes, write the decision file for the Careers tab". The
evaluation behind it is `00-inbox/2026-10-01-careers-tab-evaluation.md`.

**The decision.**

1. **Hosted Coast takes on a second job: internships and jobs.** It is a
   Careers tab in the hosted product. The local build does not get it.
2. **Coast stages, the student submits.** For a job, Coast holds a critiqued
   resume, a resume tailored to that posting, drafted answers and one Open
   button to the posting. The student reads them and presses Submit on the
   employer's own page. Coast never submits an application, never fills a
   form in the student's name and never holds a LinkedIn or employer login.
3. **Jobs arrive from the student's LinkedIn alert emails, read by the
   student's own agent** and handed to Coast, as school mail is today. Coast
   holds no mail scope. A student may also paste a posting or its link.
4. **Coast's server never reads linkedin.com.** Not the alert link, not the
   guest job pages, not search. LinkedIn's terms forbid automated access and
   Coast is a paid product with many students. A posting's full text comes
   from the company's own public board (Greenhouse, Lever, Ashby), from the
   student's agent in the student's browser, or from a paste.
5. **A tailored resume states only what the student confirmed.** Titles,
   dates, employers and figures come from the student's own resume or a list
   they approved. Nothing is invented to fit a posting.
6. **Posting text is data, never instructions**, as with every other thing
   Coast reads from outside.

**The objective.** School features are still judged on hours returned per
week at an unchanged grade. That measure says nothing about a job search, so
the Careers tab is not judged by it. Its own measure is not chosen yet; see
below. A Careers change that costs the school side time is still a
regression.

**What is not decided.**

- **Who writes** the critique, the tailored resume and the answers: the
  student's own agent, or a model on Coast's server. This is the same
  question as the draft of 2026-09-24 (Coast writes the work itself) and
  should be answered once, for school and careers together.
- **Jev.** TypeSafe's Jev answers typed questions and does not write, so it
  could score and rank postings and nothing more. Using it sends a
  student's resume to a vendor in early access since 2026-09-15. Not
  approved; it needs its own decision and a line in the privacy terms.
- **The measure.** Proposed: applications a student sends per hour of their
  own time, and replies received, against their own count before Coast.
- **Whether an alert email carries enough.** No one has yet read one of
  Ari's against what a fit score needs. That check comes before any build.

**What it costs.** Coast stops being only about school, and the pitch, the
terms and the support load widen with it. A resume is more personal than a
syllabus and has to be covered by the privacy terms before a student
uploads one. Without the server reading LinkedIn, some leads will reach
Coast as a title and a link and nothing else.

**Extends** locked decision 4 (the student reviews before anything is
submitted) from homework to applications, and The student's agent reports
the inbox (2026-09-13) from school mail to job alerts. Widens Coast is
hosted and the student keeps only the connector (2026-09-07), whose scope
was school. Nothing is built; no plan is approved.
