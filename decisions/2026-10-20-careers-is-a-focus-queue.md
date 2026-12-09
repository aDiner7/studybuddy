---
title: Careers is a focus queue
date: 2026-10-20
status: accepted
owner: Ari
---

Ari, 2026-10-20, on the one page of 2026-10-19: "it looks like shit, and i cant look at the right side displayed
info until i scroll down the left list. it should look like a crm for outbound pipeline etc thats easy to use". Of
three mock-ups (a focus queue, a stage board, a three-pane CRM; `design/careers-crm/`) he picked the focus queue. He
said a row of the pipeline is a job and the people at it, 20 to 60 live jobs a week, and that this page alone may
break the dashboard's no-boxes rule.

This changes how `/careers` is laid out, not what it does: the groups, the panes, the approve rules and the page in
Claude are those of 2026-10-19.

## What is decided

1. **A pipeline bar** under the head counts each group (Needs you, Finn is working, Worth a look, Sent and closed,
   Hidden) and jumps to it in the queue.
2. **On a laptop the page under the head never scrolls.** The queue scrolls in its own column and the open job's
   record in its own beside it, so a job picked low in the list is read without scrolling back up. Its one step
   (Approve and send, or Have Finn fill it) stays in sight at the record's foot.
3. **A row leads with the company**: its mark (its initial on one of the eight tints), its name, the role and place
   under it, its state with a dot. A pasted job with no company leads with its title.
4. **A record opens on where the job stands**, Found, Read, Written, Filled, Approved, Sent, with the step it waits
   on marked. A closed job shows none.
5. **J and K** open the next and the previous job. Without the script every row is still a link.
6. The hidden jobs and How it works close the queue. A phone keeps the list, a picked job taking the screen.

Not decided here: People and Companies views (the hiring-manager data of 2026-10-19 now exists for them), and an
activity history in the record, which waits until Coast stores one.
