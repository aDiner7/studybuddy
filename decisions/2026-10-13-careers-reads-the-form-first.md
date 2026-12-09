---
title: Coast Careers reads each Greenhouse form's questions before the sitting
date: 2026-10-13
status: accepted
owner: Ari
---

Ari, 2026-10-13, approving step 13 with both recommendations
(`00-inbox/2026-10-13-careers-reads-the-form-first-plan.md`).

**The decision.**

1. **Greenhouse only, through its official public job-board API**
   (`?questions=true`), the host the board feed already reads. Ashby's
   application page uses an undocumented API, and Coast does not call it.
   Ashby and Lever forms are read on the page by the agent, as before.
2. **The night reads each Greenhouse job's form once,** before staging, never
   on a request. It reads 20 at most a student a night, and tries a busy board
   again the next night.
3. **Each question is sorted by its words, never by a model:** one a
   standard answer covers, one the resume carries, free text for the
   drafted answers (their brief lists it), a choice only the student can make,
   or one left on the form. A long label is the employer's own statement and is
   never matched to a standard answer. Every "have you worked here
   before?" question is the student's (Ari, 2026-10-13).
4. **The student answers a job's own choices before the sitting:** the week
   lists them with the job, and the agent records each choice with
   `careers_form_answer`, exactly as an option reads. An unanswered one is left
   on the form.
5. **The pack hands over `questions`,** each with where its answer comes from.
   The rules say a question marked as the student's is filled only with the
   answer given in Coast.

**Not changed.** Nothing is guessed, and the student presses Submit
(decision 2026-10-01).
