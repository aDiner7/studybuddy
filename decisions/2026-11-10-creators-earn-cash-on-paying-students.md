---
title: Creators earn cash on paying students, and nothing before
date: 2026-11-10
status: accepted
owner: Ari
---

# Creators earn cash on paying students, and nothing before

Narrows [Coast is $7.99 a month after a 7-day free trial, and only Muse is free](2026-11-08-coast-is-seven-ninety-nine-a-month.md): its "a referral earns a free month only, no cash" still holds for students, and no longer holds for creators. Extends [A creator who is not a student can hold a referral link](2026-10-01-a-creator-who-is-not-a-student-can-hold-a-referral-link.md), whose $10 amounts it replaces for creators.

**Context.** On 2026-11-10 Ari read Grok's micro-creator plan (sub-1K TikTok accounts posting for Coast). Grok proposed paying creators on two meters, verified views and paid subscribers. Ari's rule: "i can pay creators for every person that signs up and pays not before". The price is $7.99 a month and may come down.

**Decision.**
- **A creator is an account Ari marks as one** on the admin account page. Any account can be marked, student or not. Students who are not marked keep the free month, unchanged.
- **A creator earns $3 at a referred student's first counted charge, and $1 at each of counted charges 2 to 12.** That is at most $14 per student. (Ari first set $8 and $2, then lowered them the same day.) A charge counts when it is a positive `first_month` or `renewal` payment with no discount applied. A discounted charge, a trial, a `promo_month`, a $0 renewal and a `comp` earn nothing and use up no stage. Nothing is paid for a sign-up, a view or a post. There is no base, retainer or first-sale bonus.
- **The amounts are fixed in dollars.** If the price drops, the $3 and $1 stay until a new decision changes them.
- **A reward is payable 14 days after its charge, and belongs to that charge.** Any refund, full or partial, or a dispute opened on that charge voids its own reward while it is owed, or books a negative line of the same amount against the next payout once it is paid. A dispute Coast later wins does not restore the reward on its own; Ari re-credits it by hand.
- **The existing self-referral rules apply:** nothing for the creator's own account, their Canvas user or their Stripe customer. A referred student who is a founding member (`students.founding`) earns the creator nothing, even if an old subscription of theirs still renews (0166 lets it).
- **Payouts are by hand, once a month,** from the existing first-of-the-month payout alert, to the handle the creator gave. Before a creator's payouts pass $2,000 in a calendar year, Ari collects a W-9 for the 1099.
- **Creators must disclose.** Every post carries an on-screen line and a caption, "Coast partner, I earn from sign-ups" (FTC, 16 CFR 255.5). Ari stops paying a creator who posts without it. Posts never call Coast free, never deny that it drafts homework the student rewrites, and never imply a Canvas or Instructure partnership.

**Cost.** Stripe keeps about $0.53 of each $7.99, leaving $7.46. On a referred student's first month Coast nets about $4.46. Each month from 2 to 12 it nets $6.46. A student who stays a full year brings in about $89.50 after Stripe and before commission, and about $75.50 after the creator's $14. Coast pays nothing for students who never pay. The risk is that creators quit before earning anything: at $3 a paying student, most sub-1K creators will earn a few dollars a month. Ari accepts that cost to avoid spending money ahead of revenue.
