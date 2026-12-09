---
title: Careers writes to companies that just raised a seed round, founders first
date: 2026-11-19
status: accepted
owner: Ari
---

Ari, 2026-11-19, after a hand trial of a widely shared job-search method (skip the boards; write to a company the
week it raises, while its founders still hire). The trial found this week's seed rounds and the people at them in a
few searches, and showed three gaps: no company published an address, the playbook forbade founders, and the
"hiring post under a day old" half needs LinkedIn or X. Spec: `00-inbox/2026-11-19-careers-funded-company-leads-spec.md`,
approved with its proposed answers.

This supersedes `2026-10-26-careers-writes-to-hiring-managers-recruiters-and-recent-hires.md` in one respect only:
the founder exception below. Everything else it decided stands.

## What is decided

1. **A funded company is a lead without a posting.** On the weekday check the agent searches funding news for
   companies that raised a pre-seed or seed round in the last 14 days and fit the student's search, and sends each
   with `submit_funded`: company, site, round, amount, date, the announcement's URL (never LinkedIn or X), and why it
   fits, in the agent's own words. At most 5 a week a student; a company is offered once
   (`funded_companies`, migration 0183: private, in the export, deleted with the student).
2. **At a funded company the founders decide.** For 90 days after the round the week asks the agent to find up to
   three people there, founders first, then anyone the announcement names; a founder ranks first among the people
   written to there. Everywhere else the agent still never looks for a founder, CEO or CTO.
3. **A guessed address is allowed there, and labelled.** At a funded company the agent may send an address it
   guessed with `email_basis` `guessed`; it goes last as every guess does, and the student is told it is a guess.
4. **The message is short.** Under five lines, one hook from the round or the person's own words, one ask: an
   internship for the student's season, or fifteen minutes.
5. **It fits inside the student's weekly message target**, never on top of it.
6. **Hiring posts under a day old are out of scope** until there is a source that keeps the LinkedIn rule.

## What it costs

One small table and one tool. The agent's own web search finds the rounds, so Coast runs no scraper and pays
nothing per call. Guessed addresses bounce more often than published ones; the student is told before sending.

## How it is judged

Replies per message to funded companies against every other message, from `outreach`, over the four weeks after it
ships. No better than the rest by then: take it out.
