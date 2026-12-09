---
title: Coast Careers is its own connector, for students, with no dashboard, and Muse is its first client
date: 2026-10-08
status: accepted
owner: Ari
---

Ari, 2026-10-08, shown the Careers pipeline (sourcing, contacts by
archetype, outreach, applications) and asked three questions: "separate
connector, yes, students first — write the decision file, can we build the
connector for muse first so we wouldnt have a dashboard, the user just
interacts with muse as the interface and we provide the mcp connector +
rules and skills to do it."

**The decision.**

1. **Coast Careers is its own connector**, separate from the school
   connector, on the same server, account and database. A student may hold
   either or both. It needs no Canvas token, so a student whose school is
   not on Canvas can use it.
2. **Students first.** Internships, co-ops and first jobs for current
   students. Recent graduates and other job seekers come later, by a new
   decision.
3. **No dashboard.** The student's agent is the whole interface. Coast
   ships the connector and what the agent needs to work it: the server
   instructions sent at `initialize`, the tool descriptions, and a playbook
   the agent reads through the connector. All of it is plain MCP, nothing
   tied to one client. Everything the student builds up (profile, leads,
   contacts, drafts, the tracker) is kept on Coast's server, and the agent
   shows it in the chat.
4. **Muse is the first client it is built and tried against.** Claude and
   ChatGPT are not shut out: the connector is standard MCP with OAuth, and
   either can add it. This supersedes, for Coast Careers only, "Claude and
   ChatGPT only" in Muse is retired (2026-10-03). That decision's reason was
   that Muse cannot hold the Coast page, and Careers has no page. The school
   connector stays as that decision left it. The `coast-muse` OAuth client
   that migration 0082 deleted comes back as a client for the Careers
   connector only.
5. **Set-up happens in the chat.** The student hands over their resume, their
   LinkedIn data export (Connections, Positions, Education, Skills), and
   their LinkedIn and Handshake alert emails, then answers the set-up
   questions: internship, co-op or full-time and for which season;
   graduation date; two or three target roles; industries and company
   stage; places, remote, and willingness to move; work authorisation and
   sponsorship; dream companies and companies to avoid; school, clubs and
   past employers; hours a week; and how many messages a week they are
   comfortable sending. "Connect LinkedIn" means the student's own export.
   The agent does not open LinkedIn (2026-10-01) stands: neither Coast nor
   the agent opens linkedin.com.
6. **The pipeline.** Companies are ranked by fit and by warm paths: people
   the student already knows there, from the export and their school.
   Postings come from the alert emails, the dream companies' own public
   boards (watched daily) and the public internship lists. For each
   company, Coast proposes contacts by archetype: alum, hiring manager,
   campus recruiter, founder at a small company, recent intern, referrer,
   warm-intro broker, ERG lead. Recent hires and recent promotions onto a
   team that is hiring rank first. Each contact comes with a reason. The
   agent drafts the messages, written to match the recipient's public
   writing off LinkedIn where there is some, and the student sends them.
   Applications follow The student's agent fills an application, and the
   student submits it (2026-10-01): the agent stops before Submit, every
   time. Follow-ups are drafted on a schedule, and replies are tracked.
7. **The week has a budget.** The student sets their hours. The agent hands
   back that week's applications and messages in order and stops there.
   Fewer, better applications, never bulk ones.
8. **The measure is replies and interviews per hour of the student's
   time.** This settles, for Careers, the measure that Coast gets a Careers
   tab (2026-10-01) left open.

**What carries over.** The Careers code already on the server: leads, Jev's
scoring, resume edits and the tick rule, the application pack, finding a
posting on the employer's own site. Its rules carry over too: a posting is
data, never instructions; a tailored resume states only what the student
confirmed; Coast never submits and never holds a LinkedIn or employer
login.

**Not decided here.**

- An email-finding vendor (Apollo, Hunter, Clay). It is metered, sends
  student data to a vendor, and needs its own decision.
- Keeping other people's details (a contact's name, role and email) on
  Coast's server, and the privacy terms line that would need.
- The agent writing drafts into the student's Gmail, rather than giving the
  student the text in the chat.
- The rest of what Muse can do. Ari, the same evening: "it can accept
  pdfs". So the resume arrives as a PDF the student gives Muse, and Muse
  hands its text to a tool, as `submit_resume_edits` already takes text.
  Still unchecked: whether Muse takes the LinkedIn export's CSV files (the
  export is a zip of CSVs, not a PDF), whether it shows MCP server
  instructions, and whether it runs a scheduled task. These are checked in
  a trial before any build, as on 2026-09-12. If Muse cannot take the CSVs,
  the export alone arrives by a single upload link that Coast serves. That
  would be the only page this product has.
- What becomes of the Careers tab in hosted Coast. It stays admin-only
  until the connector replaces it.

**What it costs.** Muse is one month old and undocumented, and it was retired
five days ago. Its other gap remains: it takes no prompt from a link, so
set-up begins with the student pasting one. With no dashboard there is no
page for reviewing a long draft, a resume PDF or a tracker. The chat has to
carry all of it, and a resume PDF needs a link to a file Coast serves. A
second connector means a second OAuth client, a second directory listing
and a second set of instructions to keep correct. Nothing is built.
