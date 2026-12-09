---
title: The student's agent reports the inbox; Coast shows the report and hands actions back
date: 2026-09-13
status: accepted
owner: Ari
---

Ari, 2026-09-13, on asking where the School mail panel went, and on
being told what it would cost Coast to read Gmail itself.

**The decision.** The School mail panel returns to the hosted dashboard,
fed by the student's own agent. Muse (or a Claude with a Gmail
connector) reads the inbox with the connector it already holds, writes a
short report each night, and submits it through a new connector tool,
`submit_mail_report`: one line per message that concerns a class, with
the sender, the subject, when it arrived, a category, a one-line summary
and, when the agent has one, the action it proposes. Coast stores those
lines in a private table, shows them on Today as "School mail", and puts
an "Ask Muse" control on each proposed action that hands the task text
back to the agent. Muse shows the draft and the student approves the
send. Coast never sends, never reads a mailbox, and never holds a mail
scope. Message bodies never leave the agent.

**Why this way, and what it keeps.** Ari: Muse and its personal-agent
infrastructure are a cornerstone of how students use Coast; the product
should expose students to what a personal agent can do. The alternative,
Coast reading Gmail, would have needed a Google restricted scope, a paid
security assessment before more than a hundred users, and weekly
re-consent until then. This costs nothing at Google and uses the
connection the Muse trial proved on 2026-09-13 (`tasks/muse-trial.md`:
connected, drafted the queue, closed with `report_run`).

The 2026-09-12 email decision stands whole: no Gmail, Outlook or IMAP
scope on Coast; sending goes through the student's agent; the only
addresses Coast returns are matched instructors. This entry extends it
with a report the agent writes and Coast displays. The hosted decision's
"Drive and Calendar only" line stands too.

**Boundaries.**

- The panel is the agent's report, labelled as such. A misread email is
  the agent's misreading, shown as a line the student can dismiss by
  ignoring it; Coast does not act on it (the local watch's rule).
- Subjects, senders, times, a summary and an action: never a body, never
  an attachment, never a thread.
- Routine lines age out after three days, dated ones after fourteen, as
  the local panel does.
- The report is not exposed back through the connector: the agent
  already has the inbox.
- A student without an agent that reads mail sees the panel with one
  line saying how to get it.

**What it costs.** A student's dashboard now shows what their agent
believes about their inbox. The report is only as good as the agent's
reading, and a free Muse plan's daily message cap may skip a night.
