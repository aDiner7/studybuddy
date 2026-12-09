---
title: "The hosted app asks Google for no restricted scope: the Drive pull and the token split are gone"
date: 2026-10-01
status: accepted
owner: Ari
---

# The hosted app asks Google for no restricted scope

Ari, 2026-10-01: "we dont even fetch recordings any more, students upload",
then "remove drive.readonly from hosted".

Supersedes [The hosted helper pulls recordings from the student's Drive](2026-09-15-the-hosted-helper-pulls-recordings-from-drive.md)
and [The shortcut's token only sends lectures in](2026-09-29-the-shortcuts-token-cannot-read-drive.md).

**Context.** Lectures reach the hosted product by upload: the Upload page,
Send to Coast, the in-page recorder, and the laptop helper watching a local
folder. The Drive pull (`coast-helper.py --drive`) was the one path that
needed `drive.readonly`, and every "also write to Google Calendar" consent
asked for it. Google classes `drive.readonly` as a restricted scope: an app
that holds one and reaches the data from or through a server needs
verification and a security assessment every twelve months before it is
public, and is capped at 100 users until then
(developers.google.com, restricted-scope verification and the Drive scope
table, read 2026-10-01). `drive.file` is non-sensitive and `calendar.events`
is sensitive: one review, no assessment.

**Decision.**

- **The hosted scope set is `drive.file` and `calendar.events`.** Docs at
  sign-in, Calendar as the opt-in extra. A grant with Calendar is the whole
  extra.
- **The Drive pull is retired, not only the consent line.** `GET
  /helper/drive`, `google_mirror.inbox_access`, and the helper script's
  `--drive`, `pull_drive` and `drive_get` are deleted. Had only the consent
  stopped asking, the route would still have minted read tokens from grants
  students already gave.
- **One helper token kind again.** The 2026-09-29 split existed so a
  phone's token could not borrow Drive. There is nothing to borrow, so
  "New laptop helper token" is gone and the laptop helper takes the same
  token as Send to Coast. A token issued under the split keeps posting
  transcripts.
- **The laptop helper stays**, for a student whose audio must not leave
  their machine: it watches a local folder, transcribes, posts the text.

**Not changed.** The local build (`src/coast/drive_inbox.py`,
`token-drive.json`): [Google Drive is the recording inbox](2026-09-02-google-drive-is-the-recording-inbox.md)
and [One Drive scope set](2026-09-05-one-drive-scope-set.md) still govern one
student's own clone and its own Google client. Do not tidy them away on the
strength of this entry.

**Left behind, on purpose.**

- `helper_tokens.drive` (migration 0051) stays in the table, unwritten and
  unread. No migration.
- A student who granted `drive.readonly` keeps that grant at Google until
  they disconnect; `include_granted_scopes` carries it through a reconnect.
  Coast no longer asks for it, records it, or uses it. No forced re-consent.
- A helper script downloaded earlier and run with `--drive` gets a 404 from
  `/helper/drive`, prints "Drive inbox: Not Found; will try again", and goes on
  transcribing the folder.

**Ari only.** The code does not change what Google reviews. In the Google
Cloud console (Google Auth Platform, Data Access) remove `drive.readonly`
from the hosted client's declared scopes. If the zip's shared client
([2026-09-05](2026-09-05-one-shared-oauth-client-ships-in-the-zip.md), which
asks for `gmail.readonly` and `drive.readonly`) sits in the same Cloud
project, that project still declares restricted scopes until the two are
separated.

**Cost.** A student whose phone recorded into Drive now sends the transcript
with Send to Coast or uploads the file's text; nothing fetches the audio for
them.

**Checked in the console, 2026-10-01 (evening).** The "Ari only" note above
is answered. Project `canvas-agent`, Data Access: no scopes are declared at
all, in any tier, so there was nothing to remove. Publishing status is In
production, External, 6 of the 100-user cap used. Both clients live in that
one project: `Coast hosted` (Web application, 2026-09-09) and `canvas-agent
desktop` (Desktop, 2026-08-28), the zip's shared client. So the project as a
whole still requests `gmail.readonly` and `drive.readonly` through the
desktop client, and a verification submitted for this project would have to
account for them. Separating the two clients into two projects is not
decided.

**The desktop client is deleted, 2026-10-01 (evening).** Ari: "nobody uses
it anymore, delete the desktop client", then "retire the local jobs and
delete the client". The six `com.studybuddy.canvas-agent*` launchd jobs on
Ari's Mac were unloaded and their plists renamed `.plist.retired`; the
`canvas-agent desktop` client was then deleted in the console (Google keeps
it restorable for 30 days, until about 2026-10-31). `Coast hosted` is the
project's only client, so the project requests `drive.file` and
`calendar.events` and nothing else. The local build can no longer sign in to
Google: `credentials.json` and the `token*.json` files in a clone are dead.
This overtakes "Not changed" above for Google access; the local build's
code and its decisions are not removed.
