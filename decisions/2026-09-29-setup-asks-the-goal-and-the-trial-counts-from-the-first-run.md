---
title: Setup asks the goal, and the trial counts from the first run
date: 2026-09-29
status: accepted
owner: Ari
---

# Setup asks the goal, and the trial counts from the first run

**Context.** Ari was impressed by HeyClicky's onboarding as a user: it asks about you, makes things for you from the answers, and does a real task with you before you leave. Coast's setup ended with "your first run is queued", and the ten free days started at sign-in, before a student had seen a single draft.

**Decision.**
- **Two quick questions, right after the Canvas paste**, one tap each, with a Skip link.
  - The goal: *Keep my grades where they are* (`maintain`) or *Raise my grades* (`improve`). There is no third option; Ari dropped "just get through". A skip answers `maintain`.
  - When they study: mornings, afternoons or evenings. This writes the existing `study_window`.
  - Setup is now four steps.
- **The agent works to the goal.** whoami returns it, and the connector's instructions say what it means: `maintain` is the least work that holds the grade, and `improve` is more care on the weakest courses.
- **The first run is offered item by item.** Once an agent is connected, the agent step shows "Ready for you": the first three staged items, each with a Start with this button that opens the run beginning with that item.
- **The ten days count from the first finished run**, through `start_trial_clock`, called from `report_run`. It applies only to the no-card sign-up trial, only on the first connector run, and never earlier than the date the account already has. The account still opens active at sign-in so that first run can happen. This amends *The free trial is ten days* (2026-09-29).
- **Replay setup** is a link in Settings (`/onboarding?replay=1`) that shows every step as it stands.

**Due this week and a warmer voice.** The first-run step lists what is due in the next seven days, from the student's own calendar feed, soonest first, above Ready for you. Only the wizard's first-run page does this, so Settings and Today pay no extra query. The setup copy got a light pass: the same facts, with a little humour.

**Not done.** The ready items come from the staged queue, oldest first; they are not ranked by goal.
