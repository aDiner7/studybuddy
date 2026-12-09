---
title: Careers re-checks each person before writing, and every message cites a dated fact about them
date: 2026-10-24
status: accepted
owner: Ari
---

Ari, 2026-10-24: "make it hyper personalized where the user is able to send messages/emails to decision makers
and hiring managers. then the info on the decision makers needs to be super accurate and up to date and the
messages we send them need to encompass that." He picked the recommended answer to four questions: the student
approves and the agent sends; re-check before each message, from public pages and the student's own Apollo, no
paid vendor; a guessed address is drafted, never sent by the agent; every message cites at least one dated fact
about the person. He approved the plan (`00-inbox/2026-10-24-careers-personal-outreach-plan.md`) with the email's
text held in Coast. This entry is its first slice. Sending is the second slice and gets its own entry, which
supersedes the "never sends" lines of 2026-10-09, 2026-10-11, 2026-10-12 and point 4 of 2026-10-19. Nothing here
changes who sends.

## What is decided

1. **A person is re-checked within 30 days before anyone writes to them.** `people.verified_at` (migration 0145,
   set from `found_at` for those already found) is when the agent last read their page. Sending a person again
   with `submit_people` re-checks them: the title is the page's today, `verified_at` is now. A message to someone
   older than that carries `verify_person` and the page to re-read, in place of their facts.
2. **Someone the page no longer names is gone.** `submit_people` with `gone` true sets `people.gone_at`. They are
   never offered for a message or an application's follow-up again, and writing to them stops (a drafted or sent
   conversation becomes stopped; one they replied to stays). Sent again without `gone`, they are back.
3. **Facts about the person, dated and sourced.** `person_facts` (0145): up to five a call, each at most 300
   characters, with its public page (never LinkedIn) and the day it happened, in the last 12 months and not in
   the future. A person keeps their five newest; one past 12 months is deleted when the person is sent again and
   by the daily retention sweep. Private, in the export, deleted with the person and with the student.
4. **Every message to a person cites one of their facts.** The week hands each message to a person their facts
   from the last 12 months as `person_facts`, or `research_person` when there is none. `submit_outreach` refuses a
   draft to a person without `facts` keys that are theirs and still in the 12 months, to someone gone, or to
   someone not re-checked in 30 days, checked without a model. A report of a draft already recorded stays a no-op
   whatever changed since. `careers_read contacts` hands the same facts or rules and never lists someone gone. The
   way to write (`WRITE`) opens on one of those facts; the company's note supports it.
5. **The student's own connections are unchanged.** These rules are for people found on public pages (`p:`
   refs); a connection from the student's own export (`c:`) is written to as before.

## What it does not do

Coast cannot see a title change by itself: freshness and gone are what it enforces, and the agent's re-read is
what catches a move. Recording an application's follow-up (`careers_followed_up`) does not check facts; its
message is handed out with the same facts or rules, and the person is never someone gone.

## What it costs

One more table and two columns per person: one more privacy-page line, the same deletion. The agent spends a few
more minutes per person finding a fact and re-reading a page each month. A message a week that would have gone
on the company's note alone waits for a fact about the person.
