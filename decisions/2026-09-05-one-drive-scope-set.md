---
title: "One Drive scope set: every consent flow for the Drive token asks for read as well"
date: 2026-09-05
status: accepted
owner: Ari
---

**Supersedes one line of the 2026-09-02 recording-inbox decision:** that
"`DRIVE_SCOPES` (uploads) is unchanged; `INBOX_SCOPES` is the wider set, and
a token granted it serves both". `DRIVE_SCOPES` now holds both scopes and
`INBOX_SCOPES` is the same list.

**What happened.** On 2026-09-05 at 11:17 Ari re-consented through
`drive_inbox.py --authorise` and got a grant with `drive.file` plus
`drive.readonly`; `--list` read the empty inbox. At 11:22 a second consent
flow for the same token file asked for `drive.file` alone, and Google
replaced the grant. By 11:30 the inbox was unreadable again and a refresh
asking for the read scope returned `invalid_scope`. The 11:22 re-grant came
from the token re-issue that the seven-day-expiry decision of the same
morning calls for; that path uses `drive_service()` with the default scopes.

**Why it could happen.** Two scope sets shared one token file, and
`google_service()` runs the consent flow with whatever scopes its caller
passes when the token is missing. So the key's powers were decided by which
caller ran first after a deletion, not by what the pipeline needs.

**Decision.** One list. `drive.file` and `drive.readonly` live together in
`DRIVE_SCOPES`; `INBOX_SCOPES` is that list under the name the inbox code
uses. Every consent flow for `token-drive.json` asks for the same set, so a
re-grant from any script produces a key the inbox can use. Not `drive`:
nothing moves, renames or deletes what the user uploaded, and the
`test_drive_inbox.py` guard against the full scope stays.

**Cost.** Uploads now hold a read scope they do not use. Accepted: the
alternative, a single consent entry point every script must route through,
is more code guarding the same door, and the token file is already treated
as a password.
