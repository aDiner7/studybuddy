---
title: The form's emailed code comes through a claim, never through Coast
date: 2026-11-04
status: accepted
owner: Ari
---

In the first live application sitting (2026-10-21), three of seven applications stalled at Greenhouse's
email-verification step: the board emails a code that dies in about fifteen minutes, and the code travelled
through the student, or through the chat, and aged out on the way. Coast holds no mail scope (2026-09-13): the
student's Gmail is read by the student's own agent, the same access `careers_mark` already trusts for what an
employer answered. So the fix is not a mail scope for Coast; it is a bound on the agent's errand.

## What is decided

1. **`careers_form_code` is a claim, not a mailbox.** Called with a job's `lead_key` during its sitting, it
   checks the job is one Coast hands over to fill (the `answers._employers` hosts, unsent, unclosed) and
   answers with the vendor's sender domain and the moment the window opened — nothing else. The agent searches
   its own Gmail connector for exactly that domain and window, types the code into the form itself, and calls
   again with `found`: the message's sender and received time.
2. **The code never comes to Coast, and neither does any part of the message.** The tool refuses a `code` key
   and any key beyond sender and received, with the refusal said in the error. What Coast keeps is the claim
   (`form_code_claims`, migration 0162): the job, the board, the domain, the window, the client, and which
   message's code was used. That table is the audit.
3. **One claim is one code.** A claim lives twenty minutes, is handed back whole to a retry inside its window,
   is spent by its one report, and is capped at three a job and ten a student in a day. The report is checked
   against the claim's own domain and window, so a claim for one job cannot spend itself on another's mail.
4. **The student-submits rule is untouched.** The claim fetches nothing and submits nothing; the agent still
   stops before Submit (2026-10-01), and the code is for a form the student is having filled in their own
   sitting.
5. **Careers writes to the event feed (EVENTS.md).** New leads arriving — the agent's alert report
   (`careers.store`) and the boards' pull (`board_feed.pull`) — emit `careers.lead`, one event per arrival
   batch; a newly recorded employer answer in `careers_mark` (interview, assessment, rejected, offer) emits
   one too, in the marking transaction. Outcomes ride `careers.lead` because the spec's v1 type list has no
   Careers outcome of its own; whether it should grow one (`careers.outcome`) is left open with the harness
   notes rather than decided here.
