---
title: A promotion code can open a free first month
date: 2026-09-23
status: accepted
owner: Ari
---

Ari, 2026-09-23, onboarding a third teammate: he wanted a Stripe promotion
code for the first month instead of a comp. A comp needs him, after the
student has signed in. A code needs nobody. But a checkout a 100%-off code
brings to $0 arrives as `amount_total == 0`, usually with
`payment_status == "no_payment_required"`, and `billing._opening` accepted
only a paid session with more than $0 charged. The student entered a card and
stayed unpaid.

**Decision.** A `checkout.session.completed` on Coast's Payment Link opens a
month as product `promo_month` when all of these hold: USD,
`payment_status` either `paid` or `no_payment_required`, `amount_total == 0`,
`amount_subtotal > 0`, and `total_details.amount_discount == amount_subtotal`.
A $0 session without a discount covering the whole price still buys nothing.
The expiry is the same as a paid first month: `month_from()`. An unknown
email is held and claimed at sign-in like any opening payment.

**No referral.** `record_payment` credits a referrer only on `first_month`, so
a free month pays nobody $10. That needed a distinct product, not an SQL
change, and no migration.

**Renewals unchanged.** The session's customer is written down as for a paid
opening, so the first $15 `subscription_cycle` invoice finds the student. If
no card was collected, or the student cancels, no renewal arrives and the
account expires on its own.

**Limits live in Stripe.** The code is first-time-customer-only, capped in
redemptions and dated. Coast does not track who redeemed which code.

**Open.** The research session confirms Stripe's current field semantics for
a fully discounted subscription checkout on a Payment Link. The rule accepts
either `paid` or `no_payment_required`. If `total_details` is absent without
`expand`, the session is ignored, which fails closed, and the fix is to read
the `discounts` array.

**Cost.** One more product name in `payments`; a misread Stripe field
fails closed (ignored), never open.
