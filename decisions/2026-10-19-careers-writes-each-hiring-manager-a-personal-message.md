---
title: Careers writes each hiring manager a personal message, and keeps their LinkedIn link for the student
date: 2026-10-19
status: accepted
owner: Ari
---

Ari, 2026-10-19: "we also need to find hiring managers emails/linkdns and write personal message to them".
Finding people and emails was decided on 2026-10-11 and 2026-10-12; this adds what was missing. He chose to keep
a person's LinkedIn link when Apollo or a public page gives one.

**The decision.**

1. **A person keeps a LinkedIn profile link** (`people.linkedin_url`, migration 0133) when the student's own
   Apollo or a public page gives one: only `https://www.linkedin.com/in/<name>`, nothing after it. It is for the
   student to open; no agent opens linkedin.com (decision 2026-10-01 stands).
2. **Someone with only a profile link is offered as a LinkedIn message**, after the addresses the student has,
   the company printed or Apollo verified, as a LinkedIn connection already is.
3. **Every message is written to that one person** (`WRITE`, carried by the contacts and the week's messages):
   one specific about their team's or their own work from the company's research note (decision 2026-10-19) or
   the page they were found on, never invented; one line on fit from the resume's ticked lines; one ask; under
   90 words; in the student's approved voice (decision 2026-10-19). Each message carries its company's note or
   `research_first`.
4. **A LinkedIn message waits on the Careers page** (one page with the Outbox; `outreach.message`, kept while drafted): the person, the text with
   Copy, Open LinkedIn, and I sent it, which records the send and drops the text. Emails stay Gmail drafts.

**What it costs.** Coast holds one more link per person and a message's text until it is sent: one more
privacy-page line, the same deletion.
