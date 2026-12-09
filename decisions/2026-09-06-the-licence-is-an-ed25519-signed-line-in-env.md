---
title: "The licence is an Ed25519-signed line in .env"
date: 2026-09-06
status: accepted
owner: Ari
---

Extends *Coast is sold per semester, access ends at term* (2026-09-02).

**Decision.** A purchase supplies `COAST_LICENCE=email|YYYY-MM-DD|sig`
for the student's `.env`. The signature is unpadded base64url of an Ed25519
signature over the UTF-8 bytes of `email|YYYY-MM-DD`. The buyer's copy
contains only the public key, also encoded as unpadded base64url.

**Why Ed25519, not HMAC.** An HMAC shared secret in the buyer's copy could
forge licence lines. With Ed25519 the verification key cannot sign them.
The source remains readable and editable; this is not tamper-proof DRM.

**Why .env.** Setup already uses that ignored, per-student file. One more
line needs no licence server, account, or separate configuration store.

**Expiry.** `Settings.load()` verifies the line before reading Canvas
fields. The expiry date is inclusive through the end of that day in
`America/New_York`; the next day refuses startup and points to a new
purchase. There is no grace period and no bypass flag. Scripts that do
not call `Settings.load()` still run past expiry.

**Issuing.** Ari runs `tools/sign_licence.py keygen` once. The private key
lives at `~/.config/coast/licence_signing.key`, as raw 32 bytes with mode
0600; keygen refuses to overwrite it. `--key PATH` overrides that location.
The private key never ships with the source. Paste keygen's public-key
constant into `src/coast/licence.py`, then use `sign EMAIL YYYY-MM-DD`
to issue each semester's line.
