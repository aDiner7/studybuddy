---
title: Run identity comes from the bearer's OAuth client, not from initialize; a refreshed access token has sixty seconds of grace
date: 2026-09-16
status: accepted
owner: Ari
---

Ari, 2026-09-16, building step 1 of the front-door decision of the same
day, which said to record "the client name from `initialize`".

**What changed in the wording.** The MCP server keeps no session. Each
POST stands alone, `initialize` is its own request with no link to the
calls that follow, and Muse's self-built client may never send one. What
every call does carry is the bearer token, and the token already belongs
to an OAuth client with the name the agent registered: Claude registers
"Claude", Muse whatever it chose. So the run record and every submission
are stamped with the client of the token that made the call, as
`changes.client` on the run and `meta.client` on the submission, each
`{id, name}`. No schema change: both columns are JSON already. Today's
"Written overnight" note reads "Claude ran at 02:04 · 19 done" from the
latest connector run; a run from before this carries no client and reads
"Your agent". This is Coast's own record of the cron firing, which the
Muse trial could not otherwise prove.

**The grace.** On a refresh the old access token used to die the instant
the new pair was issued. Ari's Muse client sent the old token a second
after a successful refresh (2026-09-14) and was told to re-link. The old
access token now keeps sixty seconds of life; a replayed refresh token
still kills the whole family, and disconnect still revokes everything at
once.

**What it does not do yet.** The chat box and the "no run in three
nights" banner still ask whether any agent holds a grant, not whether
the chosen one does. With names recorded that becomes possible, and it
needs a mapping from registered names to the three preferences: its own
change.
