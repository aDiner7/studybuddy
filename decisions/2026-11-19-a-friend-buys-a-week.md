---
title: "A friend buys a week, and the share comes at the win"
date: 2026-11-19
status: accepted
owner: Ari
---

# A friend buys a week, and the share comes at the win

Supersedes the reward of [Coast is free: 7 days, then three friends keep it free](2026-11-16-coast-is-free-and-three-friends-keep-it-free.md)
in one respect: friends one and two now earn something. Who counts as a friend, the 7 free days and the unlock for
good at three are unchanged.

## Why

Production on 2026-11-19 (read-only diagnostics): no account has ever referred a friend; every account on a free
week is a new Muse student; one (08257da9) was locked out on 17 Nov while using Muse nightly, and the healthiest Muse
account (f20e653f) was due to lock out the same night. Three friends from someone a week in is too big an ask, it
reaches them as a deadline, and what they had to send was a sign-up link. Ari wants students to share to spread
Coast, with the free time as the lever.

## Decision

1. **Each counted friend adds 7 days** to the referrer's end date, counted from the later of that date and today; an
   expired referrer is reopened for those 7 days through `record_payment` (a $0 comp). Three still unlock Coast for
   good. An account with no end date (founding, unlocked) has nothing to move. Once per friend: migration 0184's
   `referral_activations.week_given_at`, given in `give_activation_months()`, so the night gives a week a friend's own
   step left. Activations from before 0184 are marked given.
2. **The share comes at the win.** `coast_write` what `"share"` makes the existing `/n/{token}` link (decision
   2026-10-06) for the student's own finished notes. It carries their invite. Muse asks once, in one line, right
   after it hands over notes for a class with a test within 14 days, at most once per class a week, never in a run
   without the student. It makes the link only on the student's yes, and the student sends it. Only notes: the
   database door refuses a mock exam, as before.
3. **What is said** changes with it: whoami's friends rule, the locked account's answer (0179) and the terms (effective
   2026-11-19).
4. **Grace, once:** on Ari's yes the same day, f20e653f and 08257da9 were given a $0 comp to 2026-11-26 (session
   `grace-2026-11-19:<id>`) by hand in production, before the night's expiry pass.

## Cost

A student who never shares still stops on day 8. A student can stretch the free time a week at a time with one
friend each. That is the point: a friend is what we want, and each one is proved as strictly as before.

## Measure

Referrals per active Muse student, and how many of the referrers' friends start, read with `.claude/diag-pmf.py`
after two weeks. Today both are zero.
