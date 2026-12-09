---
title: Mock exams come in two rounds, the second staggered to the last lectures
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29: "we supposed to have two rounds, one 14 days out (easy,
moderate, hard) one week out (advanced moderate, advanced hard x2)", and,
because an exam covers the lectures up to it, round two staggered.

On the hosted product each exam gets six papers, each staged on its day
(`coast.exams.PAPERS`):

| Paper | Staged |
|---|---|
| easy, moderate, hard | 14 days out |
| advanced moderate | 7 days out |
| advanced hard | 5 days out |
| second advanced hard | 2 days out |

Each paper is written from everything taught by the day it is staged, and
its brief carries `through` and a `cutoff` line the paper opens with ("covers
what was taught through Mon 21 Sep"). An exam Coast learns of late gets every
paper whose day has passed at once. A changed source set still retires and
re-stages the papers not yet written; a paper already written is not staged
again at its level, since the later papers carry the later lectures.

Today's exam strip comes with the first written paper, from 14 days out
(`MOCK_LEAD_DAYS`), and opens the newest paper.

## What it supersedes

For the hosted product, the one-week lead and the moderate / hard /
extra-hard tiers of `2026-09-04-mock-exams-are-staged-a-week-out-and-lean-on-the-lectures.md`
(its lecture weighting stands), and the "within seven days" clause of
`2026-09-29-ready-for-you-and-the-exam-countdown.md`. The local build keeps
`LEAD_DAYS` and `LEVELS` and its single round.

## Cost

Six papers an exam instead of three: twice the student's agent's writing per
exam, spread over two weeks.
