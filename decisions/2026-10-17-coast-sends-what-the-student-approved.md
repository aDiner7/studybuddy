---
title: Coast sends what the student approved, from the Outbox or the chat
date: 2026-10-17
status: accepted
owner: Ari
---

Ari, 2026-10-17, after his agent filled Valon, Ramp and Figma and he had to
press Submit on each tab himself: "instead of the user needing to click submit
in the form they should be able to in the chat like when you ask me for
permission", then "you need to show/display all the answers you filled in for
me to edit/approve, like how it works when you send a mail on my behalf".
Of three mock-ups he chose C, the Outbox (a list of applications and the open
one's answers), and picked the recommended answer to four questions, with one
change: Send must work both in the chat and on the page.

This supersedes "the student presses Submit" in
`2026-10-01` (the agent fills and the student submits) and in
`2026-10-16-careers-reads-all-asks-once-fills-all.md`, for an admin.

## What is decided

1. **The student approves each job; the agent sends.** A yes is kept on the job
   (`job_leads.approval`, migration 0122): when, from where (`page` or `chat`),
   and a fingerprint of the answers the pack hands the agent (the tailored
   resume's text, the drafted answers, the standard answers, the form's
   questions with the student's choices). Any change to them voids it:
   `get_application` then says `approval` "changed" and hands no send rules.
2. **The yes is pressed on Coast's own site.** The Outbox (`/careers/outbox`)
   ticks jobs and posts `/careers/approve`, in the student's browser only: the
   route refuses a request drawn for the page in Claude, and the page in
   Claude is read-only with a link to the site, because the agent presses
   that page's buttons through its own connector. In the chat the agent shows
   every answer, asks "Send <company>?", and on a plain yes calls
   `coast_write "approve_send"`, which records a *request* and sends nothing
   (security review, 2026-10-17: a posting's words could make the agent say it
   heard a yes; Ari chose "chat asks, Outbox click confirms"). Both carry the fingerprint of the answers
   the student was shown (the pack's `fingerprint`), and Coast keeps the yes
   only if the job's answers are still those (Codex, 2026-10-17: a yes read
   off the answers at the click covered ones changed after the student read
   them). Only a job the agent has filled can be approved, since the yes is
   to the filled tab.
3. **What is shown is what Coast gave the agent.** The Outbox shows the pack,
   never the form: `report_fill` still carries field names, never what was
   typed, and the page says the form in the browser is the record.
4. **The agent presses Submit only on an approval that stands**, checks each
   box took its value (Ashby showed an email it had not taken, twice, on
   2026-10-17), reads the page, and reports `confirmed`, or the names of the
   fields the form flagged (`form_flagged`): never the page's words, which can
   quote an answer. A form that refuses it may be retried once with the same
   answers; anything more goes back to the student. Each press is judged
   against the answers as they are at that report, so a yes to answers since
   changed covers no later press (Codex, 2026-10-17). A confirmed press on a
   standing approval marks the job sent. A press nobody approved is still
   warned of.
5. **Admin only**, as the week's sitting is, until Ari has used it live. Claude
   asks the student before each Submit click whatever Coast says.

## What it costs

**An agent driving the student's own browser can press Send.** The site can
tell a request drawn for Claude from a browser's, but not a person from Claude
in Chrome working in the signed-in browser (Codex, 2026-10-17). Ari accepted
this while the Outbox is his alone: the agent's rules forbid opening the
Outbox, and Claude in Chrome asks per site. **Before any other student gets the
Outbox, Send requires a passkey (Touch ID)**, which a browser agent cannot give.
A yes kept before the site alone approved, or any not pressed there, counts
for nothing (`site` marks a press on the site).

The Outbox cannot see a field the agent typed off-script; the rules forbid it
and the page says the form is the record. Editing an answer inside the Outbox
is not built: the student tells the agent, and the change voids the approval.
