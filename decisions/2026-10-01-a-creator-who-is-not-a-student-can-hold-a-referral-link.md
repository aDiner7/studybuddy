---
title: A creator who is not a student can hold a referral link
date: 2026-10-01
status: accepted
owner: Ari
---

Ari, 2026-10-01, asked whether a creator with no Canvas account should be
able to refer students: "yes, creators who aren't students can hold a
referral link".

This extends *Referrals pay twice, in cash or a free month* (2026-09-29)
and *Earn is its own tab* (2026-09-30), which both assumed the referrer is
a student with a dashboard.

**The decision.** Anyone who signs in to Coast with Google can hold a
referral link and be paid on it, whether or not they ever link Canvas. The
reward is the one every referrer gets: $10 at a referred student's first
payment and again at their third, paid by hand to the handle they give.
Nothing else about referrals changes.

**What is true today, read from the code on 2026-10-01.**

- A creator can sign in, and has a referral code the moment anything asks
  for it (`billing.referral_code`).
- They cannot see it. Home sends an account with no Canvas link to the
  wizard every time (`app.py`, `home`: `linked is None`), and Earn is a
  dashboard tab. The admin pages do not show a code either.
- They do not last. Sign-in opens the ten-day trial; `expire_accounts`
  ends it; `purge_accounts` deletes the account thirty days later. The
  link then stops working, every friend not yet paying loses
  `referred_by` (`ON DELETE SET NULL`), and every reward row goes with the
  account (`referrals.student_id ... ON DELETE CASCADE`), owed ones
  included.

**What follows from it.**

1. A creator's account is comped at `/admin/comp` with a far expiry before
   their link is sent to anyone. A comped account is active, is never
   expired or purged before that date, and has a plan line, so the Earn
   block renders for it. Until something better exists this is a step Ari
   does by hand for each creator, and forgetting it loses their rewards.
2. The creator needs a page that shows their link, their payout handle and
   their friends without the dashboard. *The dashboard opens at the
   agent's first call* gates only home; a page at its own address still
   opens. Ari chose it the same day: `/earn` shows the Earn tab's own
   block, in the wizard's frame, to any signed-in account when billing is
   on, and its Save comes back to `/earn`. No migration, no mark on the
   account.
3. The reward kind stays the referrer's choice. A free month is no use to
   a creator; the default is cash, and the brief says cash.
4. The self-referral rules stand unchanged: same email, same Canvas user
   or same Stripe customer earns nothing.
5. The Terms' Referrals paragraph already says "a friend who signs up with
   your link" and does not require the referrer to be a student. No
   wording change is owed by this decision.

**What it costs.**

- A creator's account is a row that looks like a student stuck in setup.
  The morning alert names it "no agent connected" (`alert.py:158`) and the
  admin dashboard counts it. Accepted for the first handful; a mark on the
  account is the fix if it becomes noise.
- Rewards have no cap and are paid by hand. One creator with reach can be
  owed more in a month than every student referrer together. Paying one
  person above the IRS reporting threshold in a year carries a tax form;
  Ari checks the figure with an accountant before the first large payout.
- A creator paid per sign-up must disclose it in the video. That is the
  brief's job, not the code's.

**Not decided.** Whether a creator's account is marked, so that it needs
no comp and stays out of the alert and the counts. Offered and put off
until there are enough creators for it to matter.

**Not reviewed.** Codex is out until 2026-10-04; the route went in on the
suite and a look in the sandbox.
