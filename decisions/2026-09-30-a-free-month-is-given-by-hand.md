---
title: A referral's free month is given by hand, and counted as a month
date: 2026-09-30
status: accepted
owner: Ari
---

# A referral's free month is given by hand, and counted as a month

Settles the open point "How a free month is applied" in [Referrals pay twice, in cash or a free month](2026-09-29-referrals-pay-twice-in-cash-or-a-free-month.md), and "How cash is paid out" as far as the code goes: both stay manual.

**Context.** On 2026-09-30 Ari asked whether the referral rewards are real. Cash was: `/admin/referrals` lists what is owed and to which handle, Ari pays by hand and marks it paid. The free month was not: choosing it wrote a reward of kind `month`, and nothing extended the referrer's access or stopped their next charge. Earn, the admin page and the monthly reminder also showed that month as "$10".

**Decision.** Ari chose a Stripe credit by hand.

- **Two steps, both Ari's.** If the referrer is subscribed, credit their Stripe customer $15 (Adjust balance) so the next charge is $0. Then give a free month at `/admin/comp`, to a month past the day their Coast ends. Then Mark given. `/admin/referrals` says so.
- **Why the second step.** Stripe applies a credit through the customer's balance, not as a discount. `billing._renewal` counts a $0 cycle invoice only when a discount covered the whole price, so it would ignore the credited invoice and the referrer's access would lapse while their subscription is live. The comp is what extends it. A referrer who is not subscribed needs only the comp.
- **A month is a month.** Earn shows cash as dollars and free months as "Free months: N owed, M given"; a month is "given", not "paid". The admin page shows "free month" with no dollar figure and a Mark given button. The first-of-month reminder says "$X and N free month(s)", and fires for months alone.

**Not checked.** The exact fields of a credit-covered invoice (`amount_paid`, `total`) were not read off a real Stripe event; Stripe's documentation confirms only that the credit is applied from the balance. The comp step is right either way.

**Out.** No automatic payout, no Stripe API call from Coast, no change to `_renewal` or to the once-per-account rule for a promotion's free month. The CSV still carries `10.00` in `amount_usd` for a month.
