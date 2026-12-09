---
title: Coast asks Stripe for three things, and a free month is one press
date: 2026-09-30
status: accepted
owner: Ari
---

# Coast asks Stripe for three things, and a free month is one press

Slice 3 of the admin dashboard. Supersedes the two-step recipe in [A referral's free month is given by hand](2026-09-30-a-free-month-is-given-by-hand.md), which stays on the page as the fallback, and the "Stripe stays out" point of [The admin dashboard acts](2026-09-30-the-admin-dashboard-acts-and-writes-it-down.md). Cash rewards are unchanged: Ari pays them by hand.

**Context.** Until now Coast only listened to Stripe's webhooks. So a free month needed a credit Ari made in Stripe and a comp he made in Coast, and ending or deleting an account left its subscription charging. A student who deleted their own account from Settings kept being charged too. Ari asked to be told the facts and approve in one press, and chose to give Coast a restricted key.

**Decision.** Ari's answers of 2026-09-30.

- **One key, three requests** (`stripe_api.py`). `COAST_STRIPE_API_KEY` is a restricted key allowed three requests: `POST /v1/customers/{id}/balance_transactions`, `GET /v1/subscriptions`, `DELETE /v1/subscriptions/{id}`. Which boxes those are in Stripe's key screen was not confirmed: Stripe's page says a GET needs read and a POST or DELETE needs write on the resource, and that a key lacking one is refused with a message naming it. With it Coast credits a customer's balance, lists a customer's subscriptions that are not cancelled, and cancels one. Unset, Coast only listens, as before.
- **Approve, on `/admin/referrals`.** The first press shows the facts: the referrer, the friend and which payment, the day the referrer's Coast ends, the day it will end after, and whether Stripe will be credited. The second credits a subscribed referrer $15, writes the transaction's id on the reward, then gives a comp a month past their end date and marks the reward given.
- **Never twice, never half.** The credit carries an idempotency key naming the reward, and its transaction id is written down before access is touched, so a second press or a retry does not credit again. If Stripe refuses or cannot be reached, nothing is given. A referrer with a Stripe customer and no key set is refused rather than given a month with a charge still coming. If a refund voids the reward between the credit and the comp, no month is given and the log says the credit stands and must be reversed.
- **A referrer with no live subscription** gets the comp and no credit.
- **End access and Delete cancel the subscription first**, at once, with no refund and no proration. If Stripe refuses, nothing is ended or deleted, so an account is never cut off while it is still charged. With no key the page says to cancel by hand, as before.
- **A student's own delete cancels it too**, best effort as every outside step of deletion is: the account goes either way, and the page says if the subscription could not be cancelled and where to do it.
- **The morning alert announces each new reward once**: counts and a link, never a name, because the push leaves the box. The facts are on the admin page behind sign-in.

**Verified against.** Stripe's API reference, read 2026-09-30: the balance transaction, the subscription list (cancelled ones left out by default), the immediate cancel (no refund unless asked), and idempotency keys (kept about a day, POST only). Every request is faked in tests and in the sandbox.

**Not verified.** No request has been made to the real Stripe. The exact fields of the $0 invoice a credit produces were not read off a real event; the design does not depend on them, because the comp extends access whatever that invoice says.

**Held.** Ari chose to build this now and deploy it after Codex reviews it (quota returns 2026-10-04). It is committed on a branch and not on master, because a push to master is deployed by whichever session deploys next.

**Out.** No automatic cash payout. No refund on cancel. No Stripe call from a student's request except their own account's deletion.
