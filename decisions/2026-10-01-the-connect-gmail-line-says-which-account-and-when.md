---
title: The Connect Gmail line says which account, and when the mail comes
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, with Gmail connected in Claude and the Inbox still saying
"Connect Gmail": "ive connected gmail to claude which is where that connect
gmail button on coast navigates me to." Then, offered the two changes: "do 1
and 2".

**What was happening.** Coast cannot see an agent's connectors. The line shows
whenever the student has no rows in `mail_reports`, and a row comes only when
the agent's run calls `submit_mail_report`, which the run prompt allows only
for a Gmail connector on the school account. So a student who has connected
Gmail reads the same line until the next run reports, and reads it for good on
a personal account.

**The decision.**

1. The Claude link goes to `https://claude.ai/customize/connectors`. Claude
   moved the page; `/settings/connectors` now only says so.
2. Every agent's line ends: "A personal Gmail is not read. Email shows here
   after your agent's next run."

**What it leaves.** A student connected on the school account with no mail in
the fourteen days still sees the line. Recording that a report came, even an
empty one, would fix that; it needs a column and a change to the tool, and was
not asked for.

Amends the wording in Gmail is connected from the app, after setup
(2026-09-28); the rest of that entry stands.
