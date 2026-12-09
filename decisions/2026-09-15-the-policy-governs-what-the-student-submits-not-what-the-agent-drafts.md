---
title: The course AI policy governs what the student submits, not what the agent drafts
date: 2026-09-15
status: accepted
owner: Ari
---

Restates decision 2026-08-28 (the tool may draft in any course; the
student reviews and edits before anything is submitted) for the hosted
product, after the first trial run showed the wording defeating it.

**What happened.** Student U's first agent run on 2026-09-15 staged ten items.
His Claude skipped four FIN-2221 notes because the quoted course policy
bans generative AI, and two ENG-2841 notes because the syllabus in the
materials bans it at every stage. It reported "6 of 10 items were never
doable by me at all due to course policy". The task text said to write the
work "as its brief and the quoted course policy say", which reads as an
instruction to obey the policy. The Muse prompt already carried the right
paragraph; the Claude task text and the server's `initialize` instructions
did not, and no brief carried it.

**Decision.** Ari, 2026-09-15: Coast drafts every staged item whatever the
course policy says. The policy is quoted so the student can decide what to
submit; that responsibility is the student's, and the draft is private to
Coast until they act on it. So:

- The task text, the Muse prompt and the `initialize` instructions say the
  same thing: write every item, including the ones whose policy forbids
  AI-written work, and repeat the quoted sentence in `notes_to_student`.
  Skip an item only when Coast itself refuses it.
- Every brief's `policy` block carries a `note` (`staging.POLICY_NOTE`)
  saying the same, so an agent reading only the item sees it.
- The quote stays at the top of every brief. Nothing hides the policy from
  the agent or the student.

**What it costs.** An agent may still decline. The text is honest about
what a draft is; it does not argue the agent into anything, and a model
that reads "prohibited at all stages of the learning process" and stops is
within its rights. That course then returns zero hours, and the honest
place to say so is the setup page when the extract comes back, not the
02:00 report. Not built here.

**Open.** The ENG-2841 extract said "no AI policy stated" while the
syllabus in the same item's materials had a ban sentence. That is an
extraction or source-selection bug, separate from this decision, and it is
the one that matters: the quote is the mechanism, and here it was wrong.

**Narrowed 2026-09-17, after a trial student's agent declined ten notes
items.** student U's Claude read ENG-2841-361's syllabus quote, which bans
generative AI at every stage, and refused every notes item for that course
and for the two whose policy extracted as UNKNOWN. It was right to be
careful and Coast was wrong to ask: a notes item and a mock paper are
revision material written from the student's own course files, and nothing
in either is ever handed in. Quoting a submission rule at the top of such a
brief and then arguing past it invented a conflict that was not there.

So the policy block leaves the notes and mock-exam briefs and is replaced
by one line saying what the item is. The homework brief keeps its quote,
because a homework draft is the one thing the student may later submit, and
that is the decision the quote is for. The rule of this entry is unchanged
where it applies.

What an agent does with a homework draft in a course that bans AI stays the
agent's call. Coast's part is to make declining cheap and recorded rather
than to argue: the standing instructions now say so plainly and early, and
name `report_run`'s skipped map as the way, because an item declined and
not named there is offered again every night. student U's ten were never named,
so they were.
