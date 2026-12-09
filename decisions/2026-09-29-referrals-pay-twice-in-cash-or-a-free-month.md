---
title: "Referrals pay twice, in cash or a free month"
date: 2026-09-29
status: accepted
owner: Ari
---

# Referrals pay twice, in cash or a free month

This replaces the amount and timing in *The referral bounty is $10 on the first month* (2026-09-07). The mechanism in *The referral link is the Payment Link* (2026-09-07) still holds: the referral code travels with the sign-up and is credited when a payment clears. The 2026-09-07 entry was written for the old "$10 first month". Coast is now $15 a month, and the free week opens at sign-up with no card (2026-09-29).

**Context.** HeyClicky's program, which Ari was looking at on 2026-09-29 (v1.0.52, 2026-09-24), gives the friend 25% off their first month and pays the referrer 25% of each payment for up to 12 months, in cash. Coast paid a flat $10 once, whether the friend stayed a week or a semester. Most students who cancel do it in their second month, so a reward tied to month 2 pays for customers who are gone by month 3. Three payments is roughly one semester. A free month is worth $15 to the referrer but costs Coast only that month's writing, about $1–3 (*server-side writing cost*, 2026-09-17). It also only pays off while the referrer stays subscribed.

**Decision.**
1. **The friend** gets the same ten free days as everyone (*The free trial is ten days*, 2026-09-29). Ari first chose fourteen days for referred friends, then ten, then made ten the trial for every sign-up, so the link carries no extra days. The referrer's pitch is Coast itself.
2. **When the friend's first payment clears** (their first $15), the referrer earns **$10 in cash or one free month of Coast**, whichever they choose.
3. **When the friend's third payment clears**, the referrer earns a **second $10 in cash or one free month**, again their choice.
4. **No cap** on how many friends a referrer can be paid for.
5. **No self-referral:** a friend with the same email, the same Canvas user, or the same card as the referrer earns nothing. A refund or chargeback cancels whatever that payment earned. If the reward was already paid, the next reward is reduced by it.
6. **The referrer sees it.** A Referrals card in Settings shows each friend who joined, how many payments they have made, and the reward they have earned or still have coming, so the month-3 reward is not forgotten.

**What it costs.** At $15 a month Coast keeps about $14.26 of each payment after Stripe's fee. A friend who pays three times brings in $42.78, and Coast pays out $20 in cash, or two free months that cost Coast about $2–6 to run. A friend who pays once brings in $14.26 against $10. That is no worse than the 2026-09-07 bounty.

**Open.**
- How cash is paid out and when. It is manual today, from a ledger kept outside the repo.
- How a free month is applied: a Stripe credit on the referrer's next invoice, or `expires_on` pushed forward for a comped account.
- Where the choice between cash and a free month is made: once in Settings, or per reward.
- The site, posters and exports still say "$10". They need new wording before this goes live.
