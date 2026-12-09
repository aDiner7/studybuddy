---
title: The shortcut's token only sends lectures in; only a laptop helper token may borrow Drive
date: 2026-09-29
status: accepted
owner: Ari
---

# The shortcut's token only sends lectures in

**Decision (Ari, 2026-09-29: "split the token").** A helper token now says
whether it may borrow Drive (`helper_tokens.drive`, migration 0051). Settings'
**New token**, the one pasted into Send to Coast, makes a token that can post
lectures (`/helper/lecture`, `/helper/transcript`) and nothing else. **New
laptop helper token**, inside the laptop helper's fold, makes one that may
also ask `GET /helper/drive` for an hour of Drive read access. Tokens issued
before the migration keep Drive access, so a helper already running keeps
working.

**Why.** Send to Coast reused the helper token, which could also borrow an
hour of read access to the student's Drive, for anyone who connected Google
with the recordings option. A shortcut on a phone does not need that. A
token dug out of an unlocked phone should be able to file a lecture and
nothing more. This amends
`2026-09-29-send-to-coast-posts-the-copied-transcript.md`, which said the
helper token is the credential.

**Not done.** "Revoke all" still revokes both kinds together.
