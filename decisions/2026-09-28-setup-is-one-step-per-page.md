---
title: Setup is one step per page
date: 2026-09-28
status: accepted
owner: Ari
---

Ari, 2026-09-28: "the onboarding should be one item per page that the user
moves from page to page after each step is successfully done."

**The decision.** `/onboarding` shows one step and nothing else: the first
gate the account has not passed (`onboarding.current_step`), numbered
"Step n of N". The order is Canvas, the free week (only when billing is
on), the calendar, the agent. A step that succeeds moves the student on
by itself: the paste renders the next page, the page watching for Stripe's
webhook or the agent's first call refreshes onto the next, and the last
step hands over to Today, as before. The page is derived from the account
on every load, never from the URL, so a refresh, Back, or a return from
Stripe or a calendar app always lands on the real next step.

**What it extends.** The 2026-09-16 rule "nothing else on the page until
Canvas is linked" (`2026-09-16-onboarding-is-one-paste-to-a-dashboard-with-courses.md`)
now holds for every step. The classes the paste found stay in view above
the second page, because the free week is asked for once the student has
seen their own classes (2026-09-25).

**What moved.** The Optional section (Google Docs, recordings, the plan)
is no longer on the wizard. It was already in Settings, rendered from the
same blocks (2026-09-19), and is reached there.

**Two limits, said plainly.**
- The calendar step cannot be verified: Coast cannot see whether a phone
  subscribed. It counts as done when the feed exists, which pressing either
  Add button or Create the feed makes. Add to iPhone hands off to the
  Calendar app and this page never reloads, so after the press the page
  offers "Added it? Continue". There is no Skip: the setup gate still
  requires a feed, and a real skip would need new stored state.
- There is no separate "You're set" page: a finished student is already
  redirected to Today, which says setup is done for a day.
