---
title: No refunds; charged each month until cancelled
date: 2026-09-28
status: accepted
owner: Ari
---

Ari, 2026-09-28: "no refunds actually you keep getting charged until you
unsubscribe."

**The decision.** Coast gives no refunds. A student is charged $15 each
month until they cancel. Cancelling stops the next charge, and Coast keeps
working until the end of the month already paid for. The terms page says
so where it showed the `[REFUND WINDOW]` placeholder.

**What this closes.** The open refund window in *Coast is $15 a month,
billed monthly, cancelled any time* (2026-09-14).

**What it drops.** Branch `fix/referral-clawback-and-cancel-route`
(8f56465, 2026-09-23) voided a referral bounty when the referred student's
first month was refunded. With no refunds there is nothing to void, so that
half (migration, `charge.refunded` handling, payouts-page `void` rows) is
not merged; it is kept on `backup/referral-void-ad75415`. The other half,
Settings always saying how to cancel even with no Stripe portal, is merged.

**Consequence.** A refund Stripe or Ari makes anyway (a dispute, a
goodwill exception) leaves the referrer's bounty owed. Check the payouts
page against Stripe before paying one in that case.
