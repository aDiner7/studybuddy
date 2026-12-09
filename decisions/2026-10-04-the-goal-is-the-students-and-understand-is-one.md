---
title: The goal is the student's again, and understand is one of three
date: 2026-10-04
status: accepted
owner: Ari
---

Supersedes the goal half of "Setup introduces Finn, and the goal is no longer
asked" (2026-10-01): the goal is a choice again, made in Settings, not in
setup. Amends the objective in CLAUDE.md.

Ari, 2026-10-04, after reading Klar (klarlabs.ai), an AI tutor sold on depth:
"i would like students to spend the least amount of time but also understand
more deeply". Asked which wins when the two conflict, Ari chose: the student
chooses.

## What it is

- Three goals: `maintain` (fewest hours at the grades they have), `improve`
  (raise them), `understand` (spend more time for a deeper grasp).
- Picked in Settings, under AI & connectors, beside the agent's name.
  Setup still does not ask: it writes `improve`, and every student starts there.
- `whoami` hands the stored goal again, `improve` when none is stored.
  Answers stored before 2026-10-01 count again as they are.
- The standing instructions say what `understand` asks of the agent: explain
  why as well as what, and quiz questions that ask why something holds and how
  it connects to earlier chapters, not only recall.
- Migration 0090 lets `preferences.goal` hold `understand`.

The hidden self-test this was first proposed with already existed: every
chapter note carries a quiz of at least five questions, answers behind Show
answer, in the reader. Nothing new was built for it.

## What it costs

`understand` is the one place Coast spends a student's hours on purpose: the
objective is least hours at the target grade, except for a student who chose
depth. Measure it as such: a student on `understand` whose reading time rises
is the feature working, and one on `maintain` whose does is a regression.
