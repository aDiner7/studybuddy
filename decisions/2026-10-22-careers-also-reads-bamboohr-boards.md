---
title: Careers also reads BambooHR boards
date: 2026-10-22
status: accepted
owner: Ari
---

PR #285 ("Careers reads Workday, SmartRecruiters and BambooHR boards") was
written on a branch cut before
`2026-10-19-careers-reads-boards-for-every-field` (migration 0132) landed on
master. That decision shipped SmartRecruiters, Workable and Workday with a
settled design: a Workday board is a company's own subdomain of
myworkdayjobs.com kept as `tenant.wd<N>.Site`, never guessed from a name,
reached only from the seed list or a posting the student's agent found
(`boards.from_url`); SmartRecruiters and Workday lists carry no words, so each
posting's words are a request of its own.

Rebasing #285 onto master, two of its three vendors were already there:

- **SmartRecruiters** — superseded; master's is equivalent.
- **Workday** — superseded, and incompatible. #285 kept a Workday board as
  `tenant.wd<N>/Site` (a slash) and let the agent name one through a
  `careers_board` tool with a `workday_names` tenant-is-the-company check.
  Master keeps `tenant.wd<N>.Site` (a dot) and 0132's slug check forbids the
  slash outright, so the two cannot share `job_boards`. Master's "never
  guessed, learned from a seed or a found posting" is the kept design; #285's
  agent-named Workday and its five hardening fixes are dropped. If an
  agent-named Workday board is still wanted, it is a fresh decision on top of
  master's shape, not this rebase.
- **BambooHR** — kept. Master lacks it, and it is additive: BambooHR hosts
  each company's board on its own `<slug>.bamboohr.com`, reached by the
  company's name like the fixed-host five, its list carrying no words. A name
  BambooHR has no board for is answered with a redirect, not a 404; the
  redirect is read as "no board" and never followed.

Migration 0136 only adds `bamboohr` to the vendor check on `job_boards` and
`board_postings`; 0132's widened slug check already admits a plain BambooHR
slug. `boards.GUESSED` now carries BambooHR beside the fixed-host five;
`boards.read`/`find`, `board_feed.LISTS_WITHOUT_WORDS` and `boards.getter`'s
host allowlist learn the vendor.
