---
title: A free week, card first, then $15 a month; nothing is drafted before it
date: 2026-09-25
status: accepted
owner: Ari
---

Ari, 2026-09-25, after finding that an unpaid account got everything,
nightly drafting included, with no end date: "it should follow how everyone
else does one week trials, you add your card and sign up via stripe then get
one week free that they can cancel anytime they want."

**Decision.**

- The Payment Link carries a 7-day free trial and takes the card up front.
  The $0 checkout is a `trial` payment: the account is `active` for seven
  days plus the card's three days of grace. The first real charge is the
  `subscription_cycle` invoice a week on and extends it a month, like any
  renewal. Cancelling in the week means no charge, and the account goes
  read-only when the week and its grace run out.
- One free week per account, the way the free month is one per account.
- The free week is step 3 of setup, straight after Canvas, once the student
  has seen their own classes. Stripe sends them back to
  `/onboarding?trial=started`, which waits for the webhook instead of
  offering the button a second time.
- With billing on, an account that has not started its week (state
  `waitlist`) is read from Canvas every night and drafted nothing: no items
  are staged, and the connector refuses `list_work`, `get_item` and every
  `submit_*` with a line the agent passes on. The read-only tools stay. A
  prompt to the agent gets the course list and the calendar, not the
  assignment's material.
- The referral's $10 is paid on the first real charge, since the checkout
  takes no money. A 100%-off code on a trial discounts that first invoice;
  the $0 invoice is the free month, once per account, and pays no referral.
- The wizard hands over to Settings only once the week has started, as well
  as Canvas, the calendar and the agent's first night.

**What this supersedes.** *There is no free tier* (2026-09-13) and, in
*Onboarding is one paste to a dashboard with courses* (2026-09-16), the
subscribe button that appears after the first run. That decision's "an
unpaid account sees what Canvas already knew and nothing is drafted for it"
stands, and is now what the code does.

**What it costs.** A card before any drafting. Students who would have tried
a free product and paid later will not start. It is how every subscription
the students know works, and a cancelled week costs Coast only the Canvas
reads.

**Waiting on Ari.** Turning on the trial on the live Payment Link (7 days,
payment method required), setting its return address to
`/onboarding?trial=started`, and one test-mode checkout whose
`checkout.session.completed` event pins the fields `billing._trial` reads.
Until the link has the trial, its button charges $15 at once, as before.
