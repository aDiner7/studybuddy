---
title: Coast is $7.99 a month after a 7-day free trial, and only Muse is free
date: 2026-11-08
status: accepted
owner: Ari
---

# Coast is $7.99 a month after a 7-day free trial, and only Muse is free

Supersedes [Coast is free](2026-10-03-coast-is-free.md), [The free trial is ten days](2026-09-29-the-free-trial-is-ten-days.md) and [Free access needs an Instagram follow](2026-10-03-free-access-needs-an-instagram-follow.md). The $15 price of [Coast is $15 a month](2026-09-14-coast-is-fifteen-dollars-a-month.md) does not come back. The cash half of [Referrals pay twice, in cash or a free month](2026-09-29-referrals-pay-twice-in-cash-or-a-free-month.md) is dropped.

**Context.** On 2026-11-08 Ari approved a landing redesign (PR 480, [decision](2026-11-08-the-landing-page-is-the-muse-first-redesign.md)) that says Coast costs $7.99/month after a 7-day free trial and runs on Muse, which is free. He chose to bring paid billing back before that page deploys, so the page is true on the day it goes live. Coast has been free since 2026-10-03, with billing off because the Payment Link secrets were unset.

**Decision.**
- Coast is $7.99 a month, one Stripe Payment Link, renewed monthly, cancelled any time from the billing portal. Billing is on when `COAST_PAYMENT_LINK`, `COAST_PAYMENT_LINK_ID` and `COAST_BILLING_PORTAL` are set on Fly, and off when they are not, as before. The Payment Link has no Stripe-side trial: Coast opens the trial itself.
- The free trial is 7 days (`billing.TRIAL_DAYS`), no card, opened at the student's agent's first call as before (decision 2026-10-02). When it ends the account is read-only until they subscribe. Thirty days after that the account is purged.
- Only Muse is free: it is the student's own AI account, and it costs them nothing. Coast is not free. The sign-up page, the terms, Settings, the connector's refusal and `/llms.txt` give the price and the trial.
- Every account that exists when this ships is comped for good, because the page they joined from said "free as a founding member". Migration 0166 sets each of them `active` with no end date. That covers waitlist, active and expired accounts, and unfollowed ones too (Ari, 2026-11-08). `students.founding` marks them, and the nightly expiry and purge pass over a founder even if a later Stripe renewal dates the account (Codex). Each founder gets a $0 `comp` payment, so the admin's MRR counts them as comped. A founder who once paid keeps the link to cancel any old subscription. Only accounts that sign up after that pay. Without this step, the first nightly with billing on would expire every account whose old trial date had passed, and purge in the same pass any account whose date was more than thirty days back: the 0085 reopening kept the old dates.
- The Instagram follow gate is retired. Migration 0166 runs `follow_release()`, so no account is left `unfollowed` and no gate message is left in an Inbox. `COAST_INSTAGRAM` is unset on Fly. The gate's code stays, off while that secret is unset.
- A referral earns a free month only, no cash: at a friend's first payment and again at their third, as before. A subscribed referrer's free month is credited at $7.99 in Stripe. Cash already owed is still paid.

**Cost.** Each student pays Coast $7.99 a month after their week. A student on Claude or ChatGPT pays that provider too, so Muse is the cheap path. Founding members pay nothing, ever, so revenue starts with new sign-ups only. An account that signs up between this deploy and the Payment Link being set gets no trial clock. It opens its 7 days at its agent's next call once billing is on.
