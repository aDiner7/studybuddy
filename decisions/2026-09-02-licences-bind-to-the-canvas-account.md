---
title: "Licences bind to the Canvas account, not the machine"
date: 2026-09-02
status: accepted
owner: Ari
---

A paid Coast licence is tied to one Canvas user ID. Not to a machine
fingerprint, not to an activation count, not to the GitHub repo.

**What happened.** Distribution came up: sending the private repo link to
paying students. A private repo blocks reshared links but not copied files,
and revoking a collaborator does not reach a copy already downloaded. A
licence key check was the answer. The first design counted machines per
key to spot resellers, which fails for anyone running Coast from a Claude
Code cloud session, where every session is a fresh machine. Ari would trip
that himself.

**Decision.** The key carries the buyer's email and an expiry, signed with
a private key Ari holds. On startup Coast verifies the signature, then
fetches `/api/v1/users/self` and checks the Canvas user ID against a
server Ari runs. The first Canvas ID seen for a key claims it; a different
Canvas ID on the same key is refused. There is no machine count and no
device slot.

**Why Canvas.** Coast cannot do anything without the Canvas account, so
the identity is not a gate a buyer can strip from the source. Every
student has exactly one. A reseller's customers each have a different one
and fail at first run. Cloud and local sessions look identical because
they present the same Canvas ID.

**What this rules in.** A small server Ari controls: one table of keys
with `canvas_user_id`, `email`, `expires`, `revoked`, and a check
endpoint. Coast caches the last good verdict for 24 hours and tolerates
seven days offline before refusing to start. This is the first component
of Coast that talks to a server Ari runs; the referral programme in the
pricing decision needs the same server.

**What this rules out.** Distributing the raw repo as the product. A
licence check inside source the buyer reads is theatre. The shipped
artefact is a packaged build; the repo stays private and collaborator
access is for early testers only.

**Open.** Where the server lives (Cloudflare Worker with KV is the
default, Ari already runs Workers). Whether the check is enforced before
the packaged build exists.

**Resolved 2026-09-02, same day.** Ari chose: Cloudflare Worker with KV;
no enforcement until the packaged build ships, so no licence code lands in
this repo yet; keys expire per semester and are re-issued on renewal.
