---
title: A personal Gmail counts when the school mail forwards to it
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01. His first Do my work run after the mail changes closed with
"Mail report: not submitted. The connected Gmail is your personal account,
not your YU inbox." Claude's Gmail connector holds one Google account, and
his is the personal one his other work in Claude reads. Offered the two ways
out, switch the connector to the school account or let Coast take a personal
inbox the school mail forwards to: "do option 2".

**The decision.**

1. The agent reads the last day's mail from the university's domains in
   whichever Gmail its connector holds: the school account, or a personal one
   the school mail forwards to. The run instructions say so.
2. `whoami` returns `school_domains`, the university's mail domains, so the
   agent knows whose mail is school mail without guessing from the student's
   address (Ari signs in to Coast with a personal one). It rides whoami's
   existing query.
3. A personal account holding no mail from those domains in two weeks is not
   receiving the school mail: the agent tells the student once and does not
   call `submit_mail_report`, so an empty report still means the school mail
   was read.
4. The Connect Gmail line ends "A personal Gmail works once your school mail
   forwards to it." in place of "A personal Gmail is not read."

**What it costs.** Coast takes the agent's word for which mail is school
mail, as it already took its word for everything in the report. Automatic
forwarding keeps the sender, so a professor's address still reads as the
university's; a message forwarded by hand does not, and is missed. Setting up
the forwarding is the student's, in their school Gmail, and a university may
switch it off.

**Supersedes** point 2's wording in The Connect Gmail line says which account
(2026-10-01), and the school-account-only rule in the run instructions of The
student's agent reports the inbox (2026-09-13); the rest of both stands. Codex
pass owed after 2026-10-04.
