---
title: "A one-month starter key, then the semester"
date: 2026-09-06
status: accepted
owner: Ari
---

Extends *Coast is sold per semester, and access ends with the term*
(2026-09-02). The per-semester price and the offline expiry check stand.

**Decision.** A new buyer may start with a one-month key instead of a
semester key. Same key format, same offline check: the buyer's email plus
an expiry date, signed by Ari, refused at startup once the date passes.
The only difference is the date, thirty days out instead of the end of
term. When the starter month ends the student buys the semester key, which
expires with the term as before. There is no standing monthly plan.

**Why not monthly outright.** Ari asked whether Coast could be charged per
month and managed the same way. It can: the key does not know what a
semester is, and the earlier rejection of a monthly price, that nothing on
the buyer's laptop expires, was overturned by the expiry check the
per-semester decision adopted. What ruled monthly out is everything around
the key. Four or five keys per buyer per term instead of one, each a manual
sign-and-send until a Stripe webhook exists, and that webhook is the server
the per-semester decision avoided. Break months in June and January that a
subscriber would have to cancel through. And a check the buyer can delete,
tested four times a term instead of once. Revenue is a wash: $59 a semester
is about $15 a month over four months, and monthly only matches that if
nobody lapses.

**What the starter month is for.** A lower price of entry. It costs one
extra issuance per buyer, not four, and uses the mechanism exactly as
designed.

**Open.** The starter price is not set. The semester price is still
disputed between $59/$39 and the $40 on the live artboards; that dispute
is unchanged by this entry. A standing monthly plan can be revisited once
key issuance is automated, at which point only the break-month and
friction arguments remain.

**What is not written yet.** Same as the parent decision: no licence code
in this repo until the packaged build.
