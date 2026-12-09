---
title: Careers' Up next in streams, Apply to all ticked, and the agent fills on any site
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26, on the live page in Claude: "the interface isnt optimal for ux. its still terrible look at how the
best designers design something similar". His account held 45 things "ready to send" and 67 new jobs: a backlog,
which no list layout makes a to-do list. From Superhuman's split inbox (one stream at a time), one-at-a-time triage,
and Huntr's and Teal's stage board, a fourth mock-up was approved the same day; then: "why do we have approve and send
and then apply for yourself", and "we need an apply to all button where finn would go and do it for all ticked ones".

**Decision.**

- **Up next is streams**, one open at a time and named in the address (`/careers?s=new|questions|apply|messages`):
  - **New jobs**, one at a time: the next undecided job whole, with **Apply (A)**, **Skip (S)** and **Later (L)**.
    Later (`job_leads.deferred_at`, migration 0151) sends it behind the rest. All of them as a list on request.
  - **Questions** only the student can answer, read ahead from each fillable job's form, answered on the page with
    the form's own options (`POST /careers/questions`, `careers_form.answer`), once each.
  - **Apply**, one list (the two kinds of finish were one task): the jobs the agent can fill first, each with a tick,
    and **Apply to ticked**, which approves them all on Coast's own site and gives the one line to send the agent in
    Claude with the browser; then the jobs the student opens themselves. What is being written folds under it.
  - **Messages** written to send, when there are any.
- **Tracker is a stage board**: Applied, Assessment, Interview, Offer, Closed (and Did it go? when one waits), the
  totals above; the messages sent under it.
- **The agent fills on any site** (supersedes the three vendors' hosts of 2026-10-01, Ari's choice of "every site"):
  any https address found on a board or by the agent, with a name that is not an IP address, no login and no other
  port, except LinkedIn and lnkd.in, which the agent never opens.
- **The student approves before the fill** (supersedes "approve the filled tab" of 2026-10-17, Ari's choice): the yes is
  to the resume and answers shown, voided by any change to them as before; the agent then fills and sends in one run.
  Up to 30 at a press. Approving stays on Coast's own site, never in Claude.

**Cost.** The agent now types the student's phone, email and answers into employer sites Coast has not vetted, and
submits without the student seeing each filled form; Coast keeps only what the agent reports. A malicious page's text
is still data to the agent (RULES), and a page that asks to sign in, agree to terms or solve a CAPTCHA still stops it.
