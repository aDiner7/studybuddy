---
title: "There is no waitlist; the site's buttons start a signup"
date: 2026-09-14
status: accepted
owner: Ari
---

Supersedes *The waitlist is a per-section board with thresholds*
(2026-09-13) and the "launch in three weeks behind a waitlist" clause of
the hosted decision (2026-09-07). The rest of both stands.

**Decision.** Ari, 2026-09-14: no waitlist. Coast is preparing to launch,
and the marketing page sells the product, not a place in line. Every
button on the page reads "Start your first month" and lands on
`/signup`, a public page on the app that shows the three steps and
starts the Google sign-in. A student who has signed in and not paid
sees "Start your first month" as step 2 of the setup page, with their
own Payment Link (the referral link with their code), and can connect
Canvas meanwhile. The announcement bar, the email forms and the
per-section board are gone; nothing on the site collects an email.

**Why.** A waitlist defers the only question that matters, whether a
student pays $10, and the per-section board would have spent three weeks
recruiting for a threshold before anyone could try the product. With the
Payment Link live the purchase is the sign-up. The account state a
signed-in, unpaid student sits in is still called `waitlist` in the
schema and the code; renaming it is a migration for no behaviour change
and is not done here.

**What it costs.** No demand signal before launch: the first data on
interest per section is the first payments. A visitor who is not ready
to pay leaves nothing behind, so there is no list to email on launch
day; the referral link and the share gate carry word of mouth instead.
