---
title: Slice 3 ships on an in-house audit, and the Stripe warning follows the customer
date: 2026-10-01
status: accepted
owner: Ari
---

# Slice 3 ships on an in-house audit, and the Stripe warning follows the customer

Supersedes the **Held** paragraph of [Coast asks Stripe for three things](2026-09-30-coast-asks-stripe-for-three-things.md); the rest of that decision stands.

**Context.** On 2026-10-01 Ari deleted a teammate's account from the admin page and Stripe still showed him subscribed. Two causes. Master could not cancel a subscription at all: the code that does was held on a branch for a Codex pass, and Codex is out of quota until 2026-10-04. And the page that warns "cancel in Stripe first" asked whether the account's latest payment was a charge; his was a comp on top of a subscription, so the page most likely said nothing. That second cause is inferred: the account's rows went with it.

**Decision.** Ari's answer of 2026-10-01: ship fully now, key and all, without waiting for Codex.

- **The warning follows the customer.** The page before End access or Delete mentions Stripe when Stripe holds a customer for the account, whatever its plan reads, as well as when the latest payment was a charge.
- **Coast promises a cancel only for a customer it can find.** A payer with no customer kept (a payment from before migration 0034) is told to cancel in Stripe by hand, key or no key, because Coast has nothing to cancel with.
- **A doubled Approve press is not a stray credit.** Two presses share one idempotency key and one month; the slower one changes nothing and no longer tells Ari to reverse the credit.
- **The review was in-house.** The agent read the whole diff against the intended behaviour and found the two faults above. Codex still reviews it when quota returns; a finding then is fixed on master.

**Not verified.** No request has been made to the real Stripe, as before. The first real End access, Delete or Approve is the test; do it on an account whose Stripe page is open beside it.

**Known and left.** If an account has two subscriptions and Stripe cancels one and refuses the other, the page says nothing was changed though one was cancelled; a second press cancels the rest. A deleted account's Stripe customer record stays in Stripe: Coast cancels subscriptions and never deletes customers.

**Correction, 2026-10-01.** The Context above says the warning "most likely said nothing" for the deleted account. That inference is probably wrong. A note from 2026-09-16 records that account's comp on 09-15 and its $15 first month on 09-16, so unless time was given later, its latest payment was a charge and the old page did print "cancel their subscription in Stripe first". The cause that is certain is the first: master could not cancel. The gap the warning fix closes is real all the same, and is pinned by a test: a comp given after a payment hid the warning.
