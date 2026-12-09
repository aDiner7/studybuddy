---
title: "The licence names the Canvas account, checked offline against the signature"
date: 2026-09-07
status: accepted
owner: Ari
---

Supersedes the server, the claim table and the check endpoint in
*Licences bind to the Canvas account, not the machine* (2026-09-02). Keeps
its identity: one Canvas user ID per licence. Keeps *Coast is sold per
semester* (2026-09-02): no server. Extends *The licence is an
Ed25519-signed line in .env* (2026-09-06) with a field.

**Decision.** The licence line is `email|canvas_id|expiry|signature`. The
signature covers all three fields, so the Canvas ID cannot be edited to
another account without the private key. At startup `Settings.load`
verifies the signature and the date offline as before. When a
`CanvasClient` is built it asks `/api/v1/users/self` whose token it holds
and refuses if the ID differs from the licence. Every client asks, every
time: there is no cache, because a cache file beside the database travels
with a copied folder and editing it would be the bypass (Codex found
exactly that in the first cut). An unreachable Canvas raises the same
`CanvasError` the sweep already treats as "Canvas unreachable", an
authorization failure raises its own subclass, and a malformed answer
fails closed; none of them passes the licence. The
pre-binding three-field line is refused, not grandfathered; it is the
shareable line this closes.

`CANVAS_BASE_URL` must be exactly an https origin on `instructure.com`,
matched as a whole string with no port, path or userinfo, where a copied
`.env` cannot point the identity call at a proxy that answers with the
buyer's ID (Codex's second-pass finding); the certificate is the check.
Whole-string, not parsed: `urlsplit` and `requests` read
`https://evil.net\@yu.instructure.com` differently (third pass), and a
whole-string match leaves two parsers nothing to disagree about. The
same check guards `self_user_id`, which the token script calls.

**What it closes.** A folder copied to a friend. The friend's own token
answers with a different ID and is refused; keeping the buyer's token
means running the buyer's Canvas account. What it does not close: a buyer
with a coding agent deleting the check from source. The ceiling from the
2026-09-02 reversal is unchanged; an interception proxy reached through
`HTTPS_PROXY` with its CA supplied by `REQUESTS_CA_BUNDLE`, both of which
`.env` can set, also sits above it: more work than deleting the check. Accepted and left alone: `scripts/rotate_token.py`
talks to Canvas without a client, so a copied folder can rotate the
friend's own token, which gains them nothing and touches no coursework.

**What it costs.** Issuance is two-step. The buyer runs
`scripts/set_canvas_token.sh`, which prints the Canvas ID before any
licence exists, and sends it in reply to the purchase email; Ari signs
with `tools/sign_licence.py sign EMAIL CANVAS_ID YYYY-MM-DD`. The site's
plan card no longer promises the key the moment you pay. Scripts that only
render cached data never build a client and so never hit the binding; a
copied folder can show a stale dashboard and nothing more.

**Why not the 2026-09-02 server.** The claim-on-first-sight design needed
a table Ari runs. Putting the ID inside the signed payload gives the same
identity check with the offline verification already shipped.
