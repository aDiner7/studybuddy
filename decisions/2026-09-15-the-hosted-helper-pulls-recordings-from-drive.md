---
title: The hosted helper pulls recordings from the student's Drive; the server lends it read access by the hour
date: 2026-09-15
status: accepted
owner: Ari
---

Ari, 2026-09-15. Extends the 2026-09-07 helper decision; carries the
2026-09-02 Drive inbox over to the hosted product.

**What.** `coast-helper.py --drive` lists `Coast / Voice recordings` in
the student's own Drive each scan, downloads files it has not seen by
Drive id into its watched folder as `<name>~<Drive id>.<ext>`, so the
path is a function of the id: a stop between download and bookkeeping is
recovered by the file being there, and two phones' identical names cannot
collide. The title posted is the name without the id. Files are stamped
with Drive's modified time and transcribed as a local file is. Any phone
can upload there.
Nothing in Drive is moved, renamed or deleted.

**How it gets in.** The server holds the student's Google refresh token,
encrypted, and keeps it. `GET /helper/drive`, behind the helper bearer
token, refreshes with `scope=drive.readonly` so the access token that
reaches the student's machine can list and download and nothing more, and
returns it with the inbox folder's id, which the server finds or makes
with its own full token. One hour per token; the helper asks again when
it is about to expire. Neither the refresh token nor the client secret
leaves the server.

**Scope.** `drive.readonly` joins the hosted scope set beside `drive.file`
and `calendar.events`, one list for every consent (2026-09-05), because
`drive.file` cannot see a file a phone dropped into a folder Coast made
(2026-09-02). Existing grants lack it: the endpoint answers 409 and the
helper prints "reconnect Google in Settings" until the student
re-consents; `include_granted_scopes` keeps the Docs and Calendar grant.
Not `drive`: nothing here writes what the student uploaded.

**Why not the server.** Server-side transcription stays out on cost
(2026-09-07). The server could pull the audio, but it would have nowhere
to send it except back to the student's machine, which is where the
helper already is.

**Why not Drive for desktop.** It works today with no code and stays a
fine answer for a student who has it. It is a second install, and on a
Mac it defaults to streaming files rather than keeping them local, which
the helper cannot read. One flag on the helper is less to explain.

**Cost.** One more scope on the unverified-app consent screen, one
re-consent for every connected student, two token refreshes an hour per
running helper, and the helper still needs whisper and a terminal left
open.
