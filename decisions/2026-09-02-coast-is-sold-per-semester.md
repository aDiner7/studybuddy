---
title: "Coast is sold per semester, and access ends with the term"
date: 2026-09-02
status: accepted
owner: Ari
---

Supersedes *Licences bind to the Canvas account, not the machine*
(2026-09-02). Ari revised the commercial model twice that evening; this is
where it landed.

**Decision.** One payment buys one semester: $59 list, $39 for the first
twenty buyers, $10 referral per purchase. Access ends when the semester
ends and a returning student buys again. There is no monthly subscription,
no auto-renew, and nothing to cancel.

**What replaces the licence decision.** No server, no Cloudflare Worker,
no KV table, no Canvas-ID claim. The key is the buyer's email plus an
expiry date, signed offline; Coast checks the signature and the date at
startup and refuses to run past the expiry. That check lives in source the
buyer can read and can remove. Ari accepts that: it is a reminder that the
term is over, not a lock, and the referral bounty is the real lever
against copying.

**Why per semester and not once.** The tool's value restarts each term:
new courses, new syllabi, new deadlines. Charging per term matches when
the student decides whether it earned its place.

**What is not written yet.** No licence code is in this repo. It lands
with the packaged build, as a new task, not as part of this decision.

**What stays true from the superseded entry.** Distribution is the source,
not a binary; the repo stays private; updates are pulled at the buyer's
choosing with nothing promised.
