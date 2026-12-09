---
title: A confirmation email marks an application sent
date: 2026-10-20
status: accepted
owner: Ari
---

On 2026-10-20 Ari's Applications tab was empty. Valon and Ramp had gone out on 17 Oct (Ari had the employers'
confirmation emails), but the agent reported pressing Submit and never confirmed it, so neither was marked sent; and
the agent read mail only for jobs already marked sent, so the confirmations were never looked for. The two were marked
sent by a one-off script at the time of the press, at Ari's word.

## What is decided

1. **`careers_read applied` lists `submitted`**: jobs whose Submit the agent reported pressing, not marked sent, not
   closed. The agent looks in the student's mail for each one's confirmation email and marks it `applied` with that
   email's sender, subject and received time; the job is sent at that time.
2. **The Applications tab has a Not confirmed group** for the same jobs, first in the queue: It went marks it sent at
   the time Submit was pressed; Open it in Jobs goes back to the job.
3. **A student's own "I sent it" on a job whose Submit was reported pressed dates it at the press**, not at the click.

Unchanged: Coast still marks a job sent from the agent's fill report only when Submit was pressed, confirmed and
approved (2026-10-17). A press alone is a question for the student or a confirmation email, never a send.
