---
title: The free week opens at sign-up, with no card; Stripe comes after it
date: 2026-09-29
status: accepted
owner: Ari
---

Ari, 2026-09-29: "for onboarding, lets take away the stripe aspect, when a
user signs up they immediately get a free week, after the week they need to
pay via stripe."

**Decision.**

- Signing in for the first time opens the free week: `billing.open_week`
  records a $0 `trial` payment through `record_payment`, session
  `week:<account>`, expiring `today + TRIAL_DAYS` on the campus date. The
  account is `active` straight away. It stays active through the seventh day
  after sign-up and expires the day after, like any other account. There is
  no card grace, because there is no card.
- The week is once per account, which `record_payment` already enforces. The
  `waitlist` check sits inside the door `open_week` (migration 0052), under
  the same row lock, so a payment landing mid-page is never followed by a week.
  The week shown is the one stored (`expires_on`), not `paid_at + 7`. It
  opens only for a `waitlist` account. A paid account never gets one, and a
  held payment claimed at sign-in comes first. An expired account stays
  read-only until it subscribes. Accounts that signed up under the card-first
  week and never started it get theirs on their next page load.
- Setup is Canvas, the calendar and the agent. The free-week step and the
  wait for Stripe's return (`?trial=started`) are gone.
- During the week, Today and Settings say when it ends and offer "Subscribe,
  $15 a month". Paying early starts the month on the day of payment, and the
  unused free days are lost. There is no cancel link, because there is
  nothing to cancel. Once the week has lapsed, the expired banner links to the
  same subscribe button. That checkout is a paid `first_month`, and the
  referral it carries pays as before.
- Stripe's card-first trials that are already running keep their own wording
  and the portal link.

**What this supersedes.** *A free week, card first, then $15 a month*
(2026-09-25) for how the week starts, and its "nothing is drafted before it".
The step list in *Setup is one step per page* (2026-09-28) loses the free
week.

**What it costs.** Every Google account gets seven nights of drafting without
a card, roughly $0.60 each at the 2026-09-17 Sonnet Batch figure. An expired
account is purged 30 days later, so a returning student is a new account
with a new week. More students start. Fewer of them convert on their own,
because nobody is charged by default.

**Waiting on Ari, before deploying.** The live Payment Link must lose its
7-day trial, and its return address should be `/` rather than
`/onboarding?trial=started`. If the trial stays on, a student subscribing
after their week gets a second Stripe trial. `record_payment` refuses it as
a duplicate, so the account stays read-only while Stripe holds a
subscription that charges a week later.
