---
title: A payment names the account that started it, not only the email on the card
date: 2026-09-15
status: accepted
owner: Ari
---

## What was decided

The subscribe button on a student's own setup page carries
`client_reference_id=<account id>.<referral code>`. The webhook resolves
that account first and falls back to the email on the Stripe customer.

## Why

The trial of 2026-09-15: a student signed in with their university Google
account and paid Stripe with a personal card and address. The webhook
matched on email alone, found nobody, and held the payment; the account
stayed unpaid while the money had been taken. Paying from a different
address than one signs in with is ordinary behaviour, not a mistake, so
the matching had to stop depending on it.

## How

`client_reference_id` already carried the referral code, so the account
id goes in front of it with a dot between. Anything that does not parse
as a UUID is treated whole as a referral code, which is what every link
already issued carries, so nothing in the wild breaks. A link a student
shares with a friend still carries the bare code: the friend pays for
their own account, which the link cannot know.

The billing role gets `student_by_id`, a door beside `student_by_email`
(migration 0033), because it may not read the students table directly.

## What this does not fix

A referred friend who pays from a third address is still matched by
email, then held. Capturing a referral at sign-up so their own subscribe
button carries their account is the next step if that happens in practice.

A payment already held under an unmatched address is not claimed
retroactively. The remedy stays `python -m coast_server.comp <email>`.
