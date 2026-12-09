---
title: "The referral link is the Payment Link, and the bounty is $5 on the first month"
date: 2026-09-07
status: accepted
owner: Ari
---

Supersedes the referral terms in *Coast is sold per semester* (2026-09-02,
$10 per purchase) and *The starter month is $10* (2026-09-06, bounty on the
semester only). The per-semester sale and the $10 starter month stand.

**Decision.** Every buyer's referral link is the Stripe Payment Link with
their code appended as `client_reference_id`:

    https://buy.stripe.com/<link>?client_reference_id=<code>

Stripe stores the value on the Checkout Session (alphanumeric, dashes,
underscores, up to 200 characters; invalid values are dropped silently),
so attribution needs no server, no account and nothing typed by the
friend. The code and the link go out in the same email as the licence key.

The bounty is $5, paid when someone starts their $10 first month through
the link and the payment clears. It no longer waits for the semester
purchase.

**Why the Payment Link.** A per-buyer promo code forces a discount on
top of the bounty, and a "who sent you" field depends on the friend
remembering. The URL parameter costs nothing per buyer and is recorded by
Stripe itself.

**Why $5 on the month.** Ari's call, 2026-09-07: the referral should pay
when the friend acts, not thirty days later, and half the sale is the
price of that. Net of Stripe's fee a referred first month returns about
$4.40; the semester purchase, if it follows, carries no bounty.

**Operations.** Ari signs every key by hand, so he sees every sale. A
script against the Stripe API lists Checkout Sessions with a
`client_reference_id`, joins them to the codes he has issued, and prints
bounties owed; the ledger is a CSV outside the repo. Payout is manual.

**Open.** Payout method and schedule (the site's `[PAYOUT METHOD]` and
`[PAYOUT SCHEDULE]`). Whether self-referrals are refused by rule or by
eye. The bounty script itself, which cannot be written until the Payment
Link exists.
