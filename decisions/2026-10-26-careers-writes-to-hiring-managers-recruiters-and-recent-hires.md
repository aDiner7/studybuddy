---
title: Careers writes to hiring managers, recruiters and recent hires, never looks for a founder, CEO or CTO
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26: "there's no point reaching out to CTO/CEO for the career suite, it needs to be hiring managers/
recruiters, and recent hires that would be good people to connect with for careers".

Supersedes the "Founder or CTO" row of the playbook's people table (2026-10-08 archetypes) and the archetype order.

- The agent never looks for a founder, CEO or CTO; `submit_people` and the playbook say so. One already in the
  student's own LinkedIn connections (or sent anyway) is still kept, offered after anyone on the team (Ari chose
  "only stop searching" over hiding them).
- Order a company's people are offered in: hiring manager, recruiter, recent hire, peer engineer, recent intern,
  other, founder, broker.
- A recent hire is someone who joined the company in the last 365 days. A title cannot show it, so the agent sends
  `joined` (YYYY-MM) from the public page it found them on; a peer-engineer or unclassified title with a recent
  month becomes `recent_hire`. A hiring-manager or recruiter title outranks it. A future month is refused.
  `people.joined` (migration 0153) keeps the month when a re-check leaves it out, and every re-check (at most 30
  days before anyone is written to) reads it again, so the label ends a year after they joined (Codex, pass 1).

Cost: a recent hire found before this, or sent without `joined`, ranks as a peer engineer.
