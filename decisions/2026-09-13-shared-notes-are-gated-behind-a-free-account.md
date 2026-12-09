---
title: "Shared notes are gated behind a free account after the first section; the share link carries the referrer"
date: 2026-09-13
status: accepted
owner: Ari
---

Ari, 2026-09-13, planning distribution for the hosted launch: when a
student shares notes with a friend, the friend must sign up to Coast to
read them fully.

**Decision.** Every lecture doc, set of notes and mock exam on the hosted
product has a share link. A viewer who is not signed in sees the summary
and the first section in full; the rest of the document and the quiz are
rendered but locked until the viewer signs in with Google. Sign-in is
free and asks for nothing but the basic profile. The gate line names what
is already built in the viewer's own sections, and a viewer enrolled in
the same section gets the whole section on unlock, not only the one doc.

The owner is never gated: signed in or through their own link, on any
device, they see all of it. PDF and Word export stay, and every export
carries a footer with the owner's referral link. The quoted course AI
policy travels with the doc and is shown above the fold.

**Referral.** The share link carries the sharer's referral code. On
sign-in the server records the referrer on the new account, and the
Payment Link shown to that account appends the code as
`client_reference_id`, so the bounty of *The referral bounty is $10 on
the first month* (2026-09-07) pays with nothing typed. This extends that
mechanism from "code in the email" to "code on the account"; the amount
and the trigger are unchanged.

**Why the gate sits after the first section.** A preview that is useless
embarrasses the sharer and sharing stops; the preview is the
advertisement. A gate that asks for money instead of a sign-in does the
same. Money comes later, from drafting, per *A free tier exists*
(2026-09-13).

**What it costs.** A forwarded PDF bypasses the gate; accepted, the
footer carries the link. Shared docs are served to people who are not
customers, so the notes renderer is a public surface and every doc is
untrusted text under the hosted security obligations.
