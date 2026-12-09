---
title: Careers asks the agent to find the people who decide, and says how to write to a connection
date: 2026-10-24
status: accepted
owner: Ari
---

Ari, 2026-10-24, after his first live week on the Careers connector: all eight messages were to his own
LinkedIn connections, and nobody who decides on his jobs had been found at any of his companies. Without a person
found on public pages, the rules of `2026-10-24-careers-checks-each-person-and-writes-from-their-own-facts.md` never
apply, and the way to write told the agent to open every message on a fact a connection never has. He chose to fix
both. This extends that decision and changes nothing it decided.

## What is decided

1. **The week asks the agent to find the people who decide.** For each company with an open job of the student's
   (not sent, not marked not a fit, not avoided) where nobody has been found on public pages, `careers_read week`
   hands a `find_people` item: the company, up to three of its jobs, and how. Find the hiring manager for the team
   and a recruiter, up to three people, on public pages only, never LinkedIn, each sent with `submit_people`
   with the page, why they decide, and at least one fact from the last 12 months. At most five companies a read,
   newest job first. It costs the student no minutes and takes none of the week's messages.
2. **A connection is not someone who decides.** The student's own connections at a company do not stop the
   search: they are written to as before, and the search for the hiring manager still comes.
3. **A search that found nobody waits 30 days.** The agent says so with `careers_searched` (`people_searches`,
   migration 0146: private, in the export, deleted with the student). Anyone found at the company ends the search
   for good.
4. **The way to write splits by who the person is.** To someone found (`p:`): open on one of their facts and cite it,
   as decided earlier. To the student's own connection (`c:`): open on what they share (how they know each other, a
   school, a past role) or one specific from the company's note, never invented, with no facts.

## What it costs

One small table, one privacy line. The agent spends minutes a company searching team and blog pages; five
companies a read bounds it. A company with no public team page is searched once a month for nothing until its job
closes.
