---
title: A mail report, even an empty one, is the sign Gmail is connected
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, after the Connect Gmail line was reworded: "do option 3
too". Option 3 was to record that a report came, even an empty one, so the
line stops asking a connected student to connect.

**The decision.**

1. The agent calls `submit_mail_report` on every run that reads the school
   mail, with no items when nothing concerns a class. The run instructions
   and the tool's description say so. An empty list was already accepted.
2. Coast reads the sign from `agent_calls`, which already logs every tool
   call: the last `submit_mail_report` Coast took in the Inbox's fourteen
   days. It rides the one query `calls.today` already makes, so no table, no
   column, no migration and no added query on the page.
3. With that sign and no mail to show, the Inbox and the mail card say "Your
   agent read your school mail Thu 1 Oct at 02:10. Nothing new about a class." and
   the card stays folded. Without it, the Connect Gmail line as before.

**What it fixes besides.** A student who pressed Done on every email was sent
back to "Connect Gmail", because Done lines are not loaded. They now get the
read line.

**What it costs.** The sign is a log, not a fact. A call past the log's 500
rows a day goes unrecorded, and a student whose agent has not reported in
fourteen days reads "Connect Gmail" again, which is wrong if the connector is
still there and right if it is not. An agent scheduled before today learns
the empty call from the standing instructions at its next connection.

**Supersedes** the "What it leaves" paragraph of The Connect Gmail line says
which account, and when the mail comes (2026-10-01): it is now asked for, and
it needed neither a column nor a change to what the tool accepts. Extends The
student's agent reports the inbox (2026-09-13): the report is now also made
when it is empty. Shipped on an in-house review; Codex pass owed after
2026-10-04.
