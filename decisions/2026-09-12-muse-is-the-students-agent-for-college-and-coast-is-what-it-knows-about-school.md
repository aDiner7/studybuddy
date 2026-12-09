---
title: Muse is the student's agent for college; Coast is what it knows about school
date: 2026-09-12
status: accepted
owner: Ari
---

Ari, 2026-09-12, the same day as the Muse research pass, the trial plan in
`tasks/muse-trial.md` and the email decision.

**The decision.** Meta's Muse (launched 2026-09-08) is the student's
personal agent for everything relating to college, and Coast is the
system of record it draws on. Muse holds the Coast connector, runs the
nightly task, reads every fact Coast has about the student's term, writes
coursework back through the existing submit tools, and does everything
outside Coast with its own connectors: email, calendar, browser,
payments, the registrar's portal. Registration is fully in: registering,
waitlisting, dropping, holds, fees, and anything else on the portal,
done by Muse under the student's direction and Muse's own approval gate.

**What this supersedes.**

- The "student keeps only a Claude connector" line of the hosted decision
  of 2026-09-07. The connector is the same; the default client is Muse,
  and Claude remains the alternative for a student who already pays for
  it. The 02:00 scheduled task becomes a Muse cron with the same text.
- The registration exclusion in this morning's email decision. That
  decision's rule that Coast never sends and never holds a mail scope
  stands; its "registration is out for the cohort" paragraph does not.
- The chat-agent spec's premise (2026-09-10) that the student's agent
  must live in Coast's page. It lives in Muse. The spec's in-app panel
  is not built; its boundaries (§12) carry over to the read tools below.

**What does not change.**

- The objective function. Every task Muse takes on is judged on hours
  returned per week at an unchanged grade. A general agent that adds
  errands the student would not otherwise do is a regression, and the
  onboarding prompt says so to Muse in as many words.
- Coast never sends a message, makes a payment, submits a registration,
  or holds a mail, payment or portal credential. Coast answers questions;
  Muse acts; the student approves in Muse.
- The AI policy rendering. The quoted policy sentence travels with every
  item Muse drafts, exactly as it does for Claude, and the student
  reviews before anything reaches Canvas.
- The local build. It gets nothing from this.

**What Coast builds, in order, each gated on the step before.**

1. The trial in `tasks/muse-trial.md`: Muse reaches the connector,
   completes OAuth, calls the tools, lands a `report_run` from a cron.
   Nothing below starts until this is green.
2. Read-only connector tools for what the dashboard shows and Muse
   cannot yet see: courses with instructor names and addresses, the
   timetable, deadlines with links, current and target grades, the AI
   policy per course, registrar dates, the student's name and campus.
   No tool takes a `student_id`; no tool returns an address that is not
   a matched instructor.
3. Onboarding shows "connect Muse" beside "connect Claude", with the
   prompt to paste. The site's data promise gains a line saying Muse
   holds the connector token inside the student's Meta VM.
4. Only if the trial shows Muse is proactive enough to use it: a tool
   listing what needs the student's attention (a deadline with no draft,
   a run that failed, an expiring token, a registration window), so Muse
   can nudge without being asked.

**Registration, specifically.** Coast supplies the plan: the courses the
student intends to take, the registrar's dates, the prerequisites as
extracted. The student tells Muse to register; Muse drives the portal
in its browser with the student's saved login; the portal's one-time
passcode reaches the student, not Muse, and the student completes it.
Drops and payments go through the same gate as everything else in Muse.
If a Muse mistake drops a class, that is between the student, Muse and
the registrar; Coast recorded an intention, never an instruction. Course
selection itself stays on the PRD's out list until its own decision.

**Risks accepted with this.**

- Muse is four days old, has no developer documentation, and documents
  no MCP for the consumer agent. Coast's endpoint needs none, but the
  custom-connector path is Meta's one sentence and a trial.
- Muse Spark's drafting quality against Claude is unmeasured. A
  side-by-side on real items is a row in the trial table. If it is
  short, Muse stays the agent and the draft tools are pointed at Claude
  for students who have it.
- Muse is US only and 18+. The cohort fits.
- Meta's roadmap is Meta's. Nothing in Coast depends on Muse in a way
  that Claude, or any agent holding the connector, cannot replace.

**Measure.** Students on Muse with no Claude plan who get a full nightly
run and at least one outside-Coast task (an email sent, a registration
done) in their first two weeks, against the hours they report saved.
