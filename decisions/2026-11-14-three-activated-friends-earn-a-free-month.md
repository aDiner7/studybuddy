---
title: "Three activated friends earn a free month"
date: 2026-11-14
status: accepted
owner: Ari
---

# Three activated friends earn a free month

Replaces the student reward in [Coast is $7.99 a month after a 7-day free trial](2026-11-08-coast-is-seven-ninety-nine-a-month.md) ("a free month at a friend's first payment and again at their third") and what was left of [Referrals pay twice, in cash or a free month](2026-09-29-referrals-pay-twice-in-cash-or-a-free-month.md). The price and trial of [Coast is $4.99 a month](2026-11-12-coast-is-four-ninety-nine-a-month.md) stand. [Creators earn cash on paying students](2026-11-10-creators-earn-cash-on-paying-students.md) is unchanged.

**Context.** On 2026-11-14 Ari proposed a free week, then three shared friends or $5 to keep going, and a free month for every three friends who convert. Two problems: Coast cannot see a share, only a friend who does something, and "three friends to keep going" made the free month worthless to the students it was meant for. On 2026-11-02 there were 0 referrals among 19 connected accounts, so a hard "three friends or pay" wall would mostly mean "pay or leave". One rule covers both ideas. A reward tied to a friend's payment pays for students who are often gone by month 3, and most friends never reach a payment in the first place.

**Decision.**
1. **Every 3 referred friends who activate earn the referrer 1 free month.** No cap. The same rule applies whether the referrer subscribes, is in their trial, or is read-only after it.
2. **A friend is activated** when they joined through the referrer's link, linked Canvas, and their agent's first piece of school work (notes, a homework draft or a mock exam) was accepted. Careers work does not count.
3. **A Canvas login counts once, ever, and only when Coast proved it:** a friend whose Canvas user at that school already activated on another account counts for nobody. The login must have been linked with a token Coast checked against that school's Canvas (paste or one click). A Canvas account linked only through the Chrome extension does not count, because the extension's listing names its Canvas user without Coast checking it, and throwaway accounts could claim invented logins. That leaves students at schools that ban tokens (Miami) without a way to earn months, which is accepted until the extension can prove who is signed in. The referrer must have proved a Canvas login of their own the same way, and nothing is earned for a friend on that login, and nothing for a creator's friends, since creators are paid in cash. Logins in the count are pinned (Ari's choice, 2026-11-14): a counted friend's login cannot be linked to another living account, and a referrer with counted friends cannot link a different Canvas login, so a referrer cannot move onto a login already counted as their friend. A shared card is not checked: a friend has usually paid nothing when they activate, so the proved Canvas login is the check.
4. **A friend's payment earns a student referrer nothing.** Months already owed are still given, and an earned reward stays owed when the friend it names deletes their account or is purged.
5. **Giving the month** (Ari's choice, 2026-11-14): a referrer Stripe has never billed gets it at once as a comp (just after the friend's step is saved, or by that night's run if that fails), and an account that had gone read-only opens again. A referrer with a Stripe customer may be subscribed, which only Stripe can say, so their month goes through the admin Approve button, which checks Stripe and credits $4.99 as now. A founding member is comped for good, so their month is left for Approve too.
6. **An expired account with at least one activated friend is kept past the 30-day purge** (Ari's choice, 2026-11-14) while the referrer works toward three.
7. **What the student is told** when the trial ends: $4.99 a month, or bring 3 friends who start using Coast.

**Cost.** A free month costs Coast that month's writing, about $1–3, and no Stripe fee. Three activated friends each cost the same during their own trials. The risk is a chain of non-payers bringing each other in: each one still needs a real Canvas login at a school and a finished piece of work, which is the fraud wall. Two students trading referrals is accepted, because both are real users. Watch the share of active accounts running on earned months against paid ones.

**Built in slices.** The activation count, the end of payment rewards, giving the month at once and the purge hold ship together in migration 0173 (Codex's review asked for the last two before payment rewards end; Ari agreed, 2026-11-14). The account page's "2 of 3" line and the new trial-end wording follow on their own branch.
