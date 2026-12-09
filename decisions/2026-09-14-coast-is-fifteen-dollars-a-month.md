---
title: "Coast is $15 a month, billed monthly, cancelled any time"
date: 2026-09-14
status: accepted
owner: Ari
---

Supersedes *A one-month starter key, then the semester* (2026-09-06) and
*The starter month is $10; the semester price waits for the data*
(2026-09-06), and the per-semester line of *Coast is sold per semester*
(2026-09-02).

**Decision.** Coast costs $15 a month. It is a subscription: Stripe
charges the card each month until the student cancels, and cancelling is
one click in Stripe's customer portal, linked from Settings. There is no
$10 first month and no semester product. The nightly agent costs the
student nothing, because a free Muse account does the writing (decision
2026-09-12), so $15 is the whole price of Coast.

**Why monthly, now.** The 2026-09-06 objection to a subscription was that
on a laptop nothing expires and enforcing renewal would need a server.
Coast is hosted since 2026-09-07 and the account has an expiry the night
enforces, so the objection is gone. A month is also the honest unit for a
tool judged on hours returned per week: the student stops paying the
month it stops earning its keep, and Coast finds out that month, not at
the end of a term. $15 is the figure the 2026-09-02 note priced a
semester from ($15 over four months, about $60).

**What this changes.** One Stripe recurring price and Payment Link, a
customer portal for cancellation, and the webhook listens for
`invoice.paid` renewals as well as the checkout. The opening payment
still buys the referrer $10 (the 2026-09-07 rule), a renewal never does.
An account's expiry is the paid period's end plus three days of grace for
Stripe's card retries; cancelling sends nothing Coast needs, because no
renewal arrives and the account expires on its own, read-only for 30
days as before. The comp command gives a month by default. The site, the
signup and setup pages and the terms say $15 a month.

**Open.** The refund window. Whether the price moves after the first
cohort's renewal data.
