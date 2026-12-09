---
title: A writer is measured on the notes eval, on the Max plan
date: 2026-10-02
status: accepted
owner: Ari
---

## What changes

Coast has an eval for chapter notes, `evals/notes/run.py`, and a candidate
writer is judged on it before anything about server-side writing is
decided. Three rules come with it.

1. **The goal is cost, at accuracy no worse than the baseline.** Coast's
   objective is hours at an unchanged grade, so a change that raises
   quality at a higher cost is a regression. The bar is the two accuracy
   claims (grounded, nothing made up) of the notes the student's own agent
   already wrote.
2. **Three reps, or the number is not read.** One rep per case swings by a
   case or two on its own.
3. **It runs on Ari's Max plan, never on an API key.** Every model call
   goes through `claude -p` on the Claude Code login. No metered API
   credit is spent without Ari's explicit yes to a stated dollar figure,
   for that run. Ari, 2026-10-02: "write the rule to not use api credits
   unless explicit aproval from me". The standing rule is his global
   `rules/api-credits.md`.

The cases are real briefs and notes from Ari's hosted account and carry
lecture material, so they stay untracked under `data/evals/notes/`. The
results and traces under `.claude/hillclimb/notes/` quote the same
material and stay untracked too. Only the code is in the repo.

## Why

Taken from Anthropic's "Automating eval design and hillclimbing"
(claude.dev): sample real production tasks, grade with the cheapest grader
that works, leave headroom, keep the noise low, and when quality is
saturated chase cost at parity. The harness was built on 2026-09-28 and
never produced a number until today.

How it grades: code checks for the brief's own format rules (the same
`SubmitNotes` validator the connector uses), then a `claude-opus-5` judge
on six yes/no claims with the brief shown as data. `probe` confirms the
judge fails empty notes, "I don't know", and another chapter's notes.

## The first numbers (2026-10-02, 21 cases)

| | baseline: the agent's existing notes, 1 rep | v1: Sonnet 5 low, one call, 1 rep (20 scored) | v2: Sonnet 5 low, one retry, 3 reps |
|---|---|---|---|
| usable | 0.14 | 0.20 | 0.48 |
| accepted by the validator | 0.24 | 0.30 | 0.81 |
| grounded | 0.76 | 0.65 | 0.76 |
| nothing made up | 0.71 | 0.75 | 0.75 |
| teaching | 0.74 | 0.96 | 0.96 |
| format | 0.39 | 0.77 | 0.79 |

- The baseline's usable and accepted are capped by age: only 6 of the 21
  agent briefs carried today's format rules. Compare on grounded, nothing
  made up and teaching.
- The retry hands the validator's refusal back once, as the connector does
  for the student's agent. It fired on 32 of 63 notes and rescued 20. The
  12 still refused: no diagram (7), eleven quiz questions (3), a quiz
  question leaning on "the lecture" (2).
- Per case, v2 is grounded in most reps for 16 of 21, the same as the
  baseline, and has nothing made up for 18 against 15. Reps disagreed on
  accuracy in 10 of 21 cases. ECO Chapter 2 was never grounded.
- The writer cost about $0.07 a note at list price on the notes that ran
  through the API.

## What it cost, and what went wrong

The baseline, v1 and the first 39 notes of v2 ran through the Anthropic
SDK on the `.env.hosted` key and billed about $21.50. Ari had said "run
this locally", meaning his Max plan; the agent read it as "on this
machine". The harness was switched the same day and the last 24 notes of
v2 ran on the plan, moving the weekly limit from 51 to 52 percent. So v2
mixes two serving paths over different cases, and the gap between them
(grounded 0.69 on the API rows, 0.88 on the plan rows) cannot be put down
to the path.

## What this does not decide

- Server-side writing is still not approved
  (`00-inbox/2026-09-24-server-side-writing-plan.md`). This is evidence
  for that decision, not the decision.
- No prompt has been changed. The harness has no train/test split yet, and
  one is needed before the first patch, so a patch is never fitted to the
  cases it is scored on.
- Codex has not reviewed `evals/`; it is locked out until 2026-10-04.
