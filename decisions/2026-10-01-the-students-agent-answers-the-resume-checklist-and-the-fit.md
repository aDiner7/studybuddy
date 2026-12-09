---
title: The student's agent answers the resume checklist and the fit
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, asking why the resume checklist and the posting-against-
resume check ran on Coast's server and not on the student's agent, and
told what moving them would cost: "move 2 and 3". He approved the plan
`00-inbox/2026-10-01-careers-checks-move-to-the-agent-plan.md`, keeping
Haiku only as the stand-in first sort.

**The decision.**

1. **No model on Coast's account is sent a resume.** `scorer.check_resume`
   and `scorer.score_posting` are deleted, with their prompts and with
   `resume.redact`, which took the contact details out before those calls.
2. **The checklist comes with the critique.** `submit_resume_edits` takes a
   required `checklist`: the five yes-or-no answers, validated as
   `ResumeCheck` and kept on the resume's row where Haiku's were. The
   critique's brief asks for them first. The two lines Coast counts itself
   stay Coast's.
3. **The second cut is a question of its own.** A new kind, `job_fit`
   (migration 0072): one a full posting that the first sort did not hide.
   Its brief carries the posting with links and addresses out, the resume
   whole, the search and the sponsorship phrase. The agent answers with
   `submit_job_fit`, whose input is `PostingScore`; Coast keeps the answer
   on the lead, deletes the question, and stages the tailored resume and
   the answers at once when it is a pass.
4. **Capped as before.** At most fifteen `job_fit` items wait at once. One
   the agent leaves is not asked again until the resume, the search or the
   posting changes.
5. **Answers Haiku already gave stand.** The questions are the same, so a
   stored checklist or cut is read as current under either name
   (`scorer.current`) until the resume, posting or search changes.
6. **Shape is checked, truth is not.** The agent's verdict is the student's
   own agent judging for that student. `check_facts` still guards what a
   tailored resume may state.
7. **Haiku stays as the stand-in first sort** when TypeSafe's key is not
   set. It reads a job's title, company and place, never a resume.

**Supersedes.**
- Item 3 of *Jev sorts the leads now, and the fifty-label test follows*
  (2026-10-01): "the second cut and the resume check stay Haiku's".
- In *The student's agent writes the Careers drafts* (2026-10-01), that a
  student with no agent connected still gets the whole tab: they get the
  first sort, the two counted checklist lines and their pasted postings;
  the fit line and the five checklist lines wait for an agent.
- The privacy page's sentences on Coast's own model account reading the
  resume, rewritten in the same commit.

**What it costs.** The fit and the checklist arrive when the agent next
runs, not on upload. Their quality depends on which agent the student has.
Each posting is one more short item on the student's plan. Careers is
admin-only, so only Ari's own account changes at the switch.

**What is left on Ari's Anthropic key:** syllabus extraction (Opus, by the
decision of the same day to leave it), and the Haiku first sort when Jev's
key is unset.
