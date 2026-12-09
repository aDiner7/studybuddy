---
title: Off-Canvas homework is staged as a prep sheet, with what only the student can do and how it is graded
date: 2026-10-29
status: accepted
owner: Ari
---

# Off-Canvas homework is staged as a prep sheet, with what only the student can do and how it is graded

Accepted by Ari on 2026-10-29: he chose to land it on train 8.

**Problem.** A Canvas assignment whose questions live in a publisher tool (MindTap, Connect, Achieve, WebAssign and the like) arrives as `external_tool` with an empty description. `undraftable_reason` dropped it, so the agent never heard of it and Today showed it owed with no help. `online_quiz` was dropped the same way. Briefs left out the rubric, the assignment group's weight, attempts, the lock date and the course's late policy, though Coast already holds all of them.

**Decision.**

1. **Prep, not answers.** A graded, still-ahead assignment that is a publisher-tool set or a Canvas quiz is staged as a homework item with `format: doc`, `task: prep` and a `write` line: the agent writes a prep sheet for the topic (key ideas, formulas, two or three worked examples, the usual mistakes), never guesses the tool's questions, never signs in to the tool and never asks for its sign-in. A past one is not staged. Attendance, video and lecture-capture tools are still skipped; Turnitin and Gradescope stay hand-in routes. A tool Coast does not recognise is treated as a publisher tool and named "the course's tool". `undraftable_reason` is unchanged, so the late-deadline counts are too.
2. **Only you.** Every brief and Today's owed entries carry `only_you`: the steps only the student can take (do it in the named tool, take the Canvas quiz, send a linked Google or Microsoft form), each with Canvas's own link, never the tool's address. Today gets an **Only you** list and the statuses "Prep ready" and "Only you". The run instructions tell the agent to name each one, with its due date, in `report_run`'s summary.
3. **Grading context.** Every homework brief adds, when Canvas or the syllabus has them: `rubric` (criteria, detail, points, ratings), `group` (name, and weight % when the course weights groups), `attempts`, `locks_at` and `late_policy`. The agent writes to the rubric's criteria.

**Bounds kept.** No scraping (locked decision 1): Coast reads only the Canvas snapshot it already stores and never opens the tool. Drafts stay private and the student hands work in (decision 4 and 2026-10-13). Nothing here lets an agent sign in to a course tool or submit as the student.

**Not done here.** Classifying and reading other off-Canvas links, a `week` read, and mail that asks for work becoming an item: later pieces, sized once the cross-student census has run.
