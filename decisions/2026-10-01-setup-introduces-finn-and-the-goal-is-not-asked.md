---
title: Setup introduces Finn, and the goal is no longer asked
date: 2026-10-01
status: accepted
owner: Ari
---

Supersedes the goal half of "Setup asks the goal, and the trial counts from
the first run" (2026-09-29), and the "a field in Settings rather than a
setup step" choice in "The student's agent has a name" made earlier the
same day. The trial clock is untouched.

Ari, 2026-10-01, on seeing the name in Settings: "This needs to be an
onboarding. I think the raise my grades or keep my grades question is not
necessary. In that step we should introduce Finn and ask if the user wants
to change names, and the user can select their preferred study time in
that step." Asked what becomes of "Raise my grades": "the standard goal
should be to raise students' grades, at the very least maintain. This goal
should be automatically defined."

## What it is

- Setup's second page is **Meet Finn**: one sentence on what the agent does,
  a name field (empty, Finn as its placeholder), and the study time that
  was already asked there. Continue saves both; Skip keeps Finn and the
  study time as it is. The progress bar calls the page "Your agent".
- The name stays editable in Settings.
- The goal is not a choice. `whoami` hands every student's agent
  `goal: "improve"`, whatever the student answered before. The standing
  instructions already say what that means (be thorough on the weakest
  courses) and are unchanged.
- `preferences.goal` stays: it is written (`improve`) when the page is
  passed, and is the mark `onboarding.current_step` reads to move on.
  Earlier answers are kept in the column and no longer read by `whoami`,
  so going back to a per-student goal is a code change, not a data repair.

## What it costs

"Improve" asks the agent for more care on the weakest courses: longer
runs on the student's own plan, and more for the student to read. CLAUDE.md
states the objective as least hours at a held grade, "not maximize grade".
This default leans the other way for the agent's effort, not for the
student's hours; if a student's reading time goes up with no grade to show
for it, this is the decision to revisit.
