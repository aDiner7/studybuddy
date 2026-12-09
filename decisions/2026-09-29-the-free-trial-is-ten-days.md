---
title: The free trial is ten days
date: 2026-09-29
status: accepted
owner: Ari
---

# The free trial is ten days

This changes only the length set in *The free week opens at sign-up, with no card* (2026-09-29). The rest of that decision still holds: no card, no Stripe, once per account, read-only when it runs out.

**Context.** Ari, 2026-09-29, while setting the referral terms: a trial that ends on the same weekday it began tends to end over a quiet stretch. Ten days ends partway through the following week, while the student has work due and has come to rely on Coast.

**Decision.**
- `billing.TRIAL_DAYS` is 10. Sign-up opens ten days `active`, and the tenth day after sign-up is still free.
- The copy says "10 days free", and "free trial" replaces "free week": on the sign-up page, in the Settings plan row, on the ended page, and in the connector's error.
- The card-first Stripe trial of 2026-09-25 stays at seven days (`STRIPE_TRIAL_DAYS`) for any account still on it. Accounts already in a sign-up trial keep the end date they were given.

**Not changed.** The marketing site never gave the trial's length ("Start your first month"). Referred friends get the same ten days (*Referrals pay twice, in cash or a free month*).
