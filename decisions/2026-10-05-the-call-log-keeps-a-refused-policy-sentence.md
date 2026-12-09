---
title: The call log keeps the first hundred characters of a refused AI-policy sentence
date: 2026-10-05
status: accepted
owner: Ari
---

# The call log keeps the first hundred characters of a refused AI-policy sentence

Amends the agent call log (`agent_calls`, 2026-09-17), which kept no argument
and no content.

In the week to 2026-10-05, 9 of 19 refused calls were `syllabus_extract`
refusing an AI-policy sentence not found in the syllabus, from ChatGPT, across
3 students. The log could not say whether the agent paraphrased, changed the
quote marks, or clipped a clause, or whether Coast's match is too strict.

**Decision.** When Coast refuses a policy sentence, the logged refusal reads
`policy sentence not in the syllabus (<mode>): '<first 100 characters>'`. That
is syllabus text the agent claims is there, not student work. It stays in
`agent_calls` (30 days, the student's own scope, read by the owner with
`python -m coast_server.calls`), and never goes to the 07:00 alert, which
carries counts and tool names only. No other argument is logged.

**Cost.** Grouping in `calls.show` now splits these refusals by sentence
instead of folding them into one line.
