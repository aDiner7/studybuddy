---
title: "REVERSAL: bring-your-own-token is not a legal distribution model"
date: 2026-08-27
status: accepted
owner: Ari
---


**Supersedes the productization note in the 2026-08-27 personal-access-token entry.**

**Finding:** Canvas's OAuth documentation states plainly that asking any other
user to manually generate a token and enter it into your application is a
violation of Canvas's API Policy.
https://canvas.instructure.com/doc/api/file.oauth.html

**What this kills:** the "local-first, students paste their own token" plan. It
is not a clever way around per-institution developer-key approval — it is the
thing the policy specifically prohibits. Shipping it would put the product in
violation from its first paying user, and the enforcement lever (Instructure or
a campus admin) is the same one that ends distribution.

**What remains true:** a token I generated for my own account, used only by me,
is fine. Nothing about the personal build changes.

**Consequences for ever selling this:**
- The only compliant multi-user path is a registered developer key plus the
  OAuth2 authorization-code flow, approved per institution. Slow, and a real
  moat once cleared.
- Or: sell to the institution rather than around it, where the admin approving
  the key is also the buyer.
- Or: the LMS-agnostic version aimed at a market whose administrators are the
  customer (corporate LMS, compliance training), where this problem inverts.

**Decision:** personal use only for now. Do not build any multi-user token entry.
Revisit the business question with the OAuth constraint as a starting premise,
not a footnote.
