---
title: Email to instructors comes off the out list; it goes through the student's own agent, never through Coast
date: 2026-09-12
status: accepted
owner: Ari
---

Ari, 2026-09-12, after the research pass on Meta's Muse (launched
2026-09-08) and the trial plan in `tasks/muse-trial.md`.

**What this supersedes.** The "email drafting" line in the hosted PRD's
out list (§6), carried there since the 2026-09-02 resequencing. It also
answers the second of the two decisions the chat-agent spec of 2026-09-10
asked for (§11.2), and changes the channel that spec assumed: not the
Canvas inbox, and still not Gmail.

**The decision.** Emailing a professor about a conflict, an extension, a
missed class or a grade query is in scope. Coast supplies the facts and
the draft; the student's own agent sends. Today that agent is Muse, which
holds the student's email connector, shows the message before it goes,
and requires the student's approval to send. Tomorrow it may be any
agent with the same three properties. Coast never sends a message, never
holds a mail scope, and never puts its own identity on one. The hosted
decision's "no Gmail" rule stands untouched.

**Why this way.** The chat-agent spec measured this as the strongest part
of that feature: it replaces the twenty minutes a student spends dreading
one email and the deadline missed by never sending it. Building it inside
Coast meant a second inference exception, a Canvas Conversations question
that is still open, and a send path Coast would have to gate and audit.
Through the student's agent it costs Coast nothing to build, the click
gate is the agent's, and the message leaves from the student's real
address, which is where a professor expects it. The trade is that Coast
does not see whether the email went; the student does, in their own
sent folder.

**What Coast does.** Read-only connector tools that give an agent what it
needs to write the email well: the course, the instructor's name and
address as extracted from the syllabus, the meeting times, the deadline
in question, and the student's name. The draft is the agent's. Nothing
in these tools sends, and nothing takes a free-text recipient: the only
addresses Coast returns are matched instructors from the student's own
courses, which keeps the chat-agent spec's boundaries (§12) as they are.
The tools ship after the Muse trial shows an agent can reach the
connector at all; until then nothing is built.

**Boundaries.**

- The student approves every send in their agent. A student who asks
  their agent to send without showing them is making that choice with
  the agent, not with Coast.
- Coast returns instructor addresses only. Deans, registrars, teaching
  assistants who are not on the syllabus, and any address typed by the
  student are out, as the spec's out list already says.
- No Gmail, Outlook or IMAP scope on Coast, ever, under this decision. A
  future in-app send would need its own decision and would reopen §11.1
  of the spec.
- Registration, drops, waitlists and anything on the registrar's portal
  are not covered here. They are out for the cohort and need a separate
  decision after the Muse trial shows how its approval gate behaves on
  real forms.

**Objective function.** Hours returned: the email that gets sent on time
instead of never. Hours cost: none at the grade. The measure is the
number of students who report a sent instructor email through the agent
in a term, against the spec's two-minute target from opening the agent
to a sent message.
