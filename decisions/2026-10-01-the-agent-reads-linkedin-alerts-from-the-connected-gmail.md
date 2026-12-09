---
title: The agent reads LinkedIn's job emails from the Gmail it is connected to, personal included
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, asked which inbox his LinkedIn alerts reach and how the
agent should get them: "personal gmail, let the agent read linkedin alerts
from it".

A personal Gmail counts when the school mail forwards to it (2026-10-01)
already lets the agent read whichever Gmail its connector holds, for mail
from the university's domains only. LinkedIn sends its job emails to the
address on the LinkedIn account, which for most students is a personal one.

**The decision.**

1. **On each run, the agent also reads the last day's mail from LinkedIn's
   job senders** in the Gmail its connector holds, school or personal. It
   is a second, separate read after the school mail.
2. **Only those senders.** The list is held in one place on the server and
   given to the agent, as `school_domains` is. It starts with
   `jobalerts-noreply@linkedin.com`; the sender of LinkedIn's recommendation
   emails is added once a real one has been looked at. Nothing else in a
   personal inbox is read for Coast.
3. **The agent hands Coast one row per job** through a new tool beside
   `submit_mail_report`: title, company, place, the job's link, which alert
   it came from, and when. Never a message body.
4. **It calls the tool even with no rows**, so Coast can tell "read, nothing
   new" from "not read", as with the mail report.
5. **Only for a student who has turned Careers on.** Everyone else's agent
   is not asked to look.
6. **A student whose connector holds the school account** and whose alerts
   go elsewhere is told once, and given the two ways out: point LinkedIn's
   emails at the school address, or forward them there.

**What it costs.** Coast's instructions now send an agent into a personal
inbox for something other than school, which the privacy terms have to say.
The sender filter is an instruction to the agent, not a lock: Coast cannot
see what an agent reads, only what it submits. An alert email carries a
lead, not the posting, so this feeds the title-level score and no more.

**Extends** The student's agent reports the inbox (2026-09-13) and A
personal Gmail counts when the school mail forwards to it (2026-10-01) from
school mail to LinkedIn's job emails. Carries out item 2 of The agent does
not open LinkedIn (2026-10-01). Coast still holds no mail scope. Nothing is
built.
