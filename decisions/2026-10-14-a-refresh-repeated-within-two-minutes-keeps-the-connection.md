---
title: A refresh token repeated within two minutes keeps the connection
date: 2026-10-14
status: accepted
owner: Ari
---

Ari, 2026-10-14, on a student whose agent connected on 12 Oct, scheduled its
nightly run on 13 Oct, and was "none connected" by the morning of 14 Oct with
an item still waiting: "why can't we get this right and make it easy and one
shot for users to schedule this", then "approve the oauth.py grace change".

**Narrows Codex passes A and B** (a consumed refresh token presented again
kills the whole family). Refresh tokens rotate, and a client can legitimately
present the old one twice: a retry after a lost response, or a scheduled run
and an open chat refreshing at once. Killing the family for that leaves the
student with no connection and no message, and the night's run does nothing.

- A consumed refresh token records when it was rotated (`rotated_at`,
  migration 0119).
- Presented again within `REFRESH_GRACE` (two minutes) by the client it was
  issued to, on a grant that is still live (generation current, family not
  revoked, student active), it gets a new pair in the same family.
- Anything else is a replay, as before: another client, after the window, or
  after a disconnect. The family dies.

**Cost:** for two minutes after a rotation, a thief holding the old refresh
token and the same client id can mint tokens alongside the student. The same
trade the 60-second access-token overlap made (decision 2026-09-16, step 1).
Codex's review of 7c831d0 made it plain that this is not bounded by the two
minutes: the graced pair refreshes normally, so a thief inside the window
keeps a branch alive beside the student until a disconnect or sign-out
everywhere, where before the student's repeat would have killed both. Ari
accepted that on 2026-10-14. The retry must name its exact client_id
(415d39a); the normal refresh path is unchanged.

Not yet confirmed that this was the cause for that student;
`.claude/diag-account-1370.py` (run by Ari on Fly) shows whether the family was
revoked by a replay. A connection already cut needs one reconnect.
