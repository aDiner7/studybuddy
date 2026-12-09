---
title: Setup is one guided page
date: 2026-10-29
status: accepted
owner: Ari
---

**The decision.** `/onboarding` shows every setup step at once, on one page,
in sequence: Canvas, Meet Finn, the agent (and the calendar when a feed
address is being shown once). Each step is drawn as a row that marks itself
done, now or to come — done above, the current step carrying the weight, the
rest below as a preview of what is left. The student walks down the one page
instead of being moved from page to page.

**What it supersedes.** The one-step-per-page rule of
`2026-09-28-setup-is-one-step-per-page.md`: the wizard no longer shows only
`onboarding.current_step` and nothing else. Everything else that decision
settled still holds — the page is derived from the account on every load,
never from the URL; a step that succeeds still redirects back to
`/onboarding` and re-renders with that step now done and the next one current;
the last step still hands over to Today; the Optional section (Google,
recordings, the plan) still lives in Settings, not the wizard.

**What does not change.** The step blocks (`canvas_block`, `questions_block`,
`agent_block`, `feed_block`, `claude_block`), the POST routes
(`/onboarding/canvas`, `/onboarding/questions`, `/onboarding/agent`,
`/onboarding/calendar`, `/onboarding/run`), every bit of validation, and the
funnel events are untouched. `onboarding.current_step` still names the first
gate not passed: it is what the page marks as the current step, and it is
still the step recorded as a funnel `view` on each load, so the funnel reads
exactly as before. The new rendering lives in `onboarding.Guided`, a class of
static methods; `render` delegates to it. Settings' Replay setup
(`onboarding.replay`) already stacked every step and is unchanged.

**Why.** The page-to-page wizard hid how much setup was left behind each
redirect; a single guided page shows the whole path at a glance and removes a
redirect between each step, which is hours returned at an unchanged grade for
nobody who stalls halfway. The stacked-step CSS (`.setup .step.done/.now/
.todo`) already existed for Replay setup, so the look is the one students
already meet there.
