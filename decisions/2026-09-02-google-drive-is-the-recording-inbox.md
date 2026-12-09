---
title: "Google Drive is the recording inbox, from any phone"
date: 2026-09-02
status: accepted
owner: Ari
---

A phone drops a lecture recording into **Canvas Agent / Voice recordings** in
Google Drive, and the Mac pulls it from there. Any phone, any recorder app.

**Why.** The iCloud inboxes (`transcribe.py`) are zero-tap on an iPhone with a
Mac, and stay. But they are Apple-only, and Coast is now heading for other
students (see the licence decision). An Android user has no iCloud; a Drive
folder is the one drop box every phone can reach. Coast already holds a Drive
grant and a per-course "Voice memos" folder, so the inbox is a folder beside
them and a poll, not a new integration.

**What it costs the user.** iOS Shortcuts cannot write to Drive silently, so
the shortcut's save sheet is one extra tap (pick Drive once; it remembers).
Android recorder apps mostly auto-upload to Drive after setup. The Drive app
itself records nothing; the user brings a recorder.

**The scope widens, deliberately and only to read.** `drive.file` cannot see a
file another app dropped into a folder this tool made. The inbox needs
`drive.readonly` on top. Not `drive`: nothing here moves, renames or deletes
what the user uploaded. The original stays in the inbox; after transcription
`upload_note_docs.py` copies the audio into the course folder, as before.
`DRIVE_SCOPES` (uploads) is unchanged; `INBOX_SCOPES` is the wider set, and a
token granted it serves both. Re-consent once: `scripts/drive_inbox.py
--authorise`.

**Polling, not watching.** Drive gives this machine no folder-change signal, so
`install-drive-inbox-launchd.sh` runs the recording watch every ten minutes.
Cheap when empty: one list call. Pulled files are tracked by Drive id in
`data/cache/drive-inbox.json`, so two phones' "New Recording 3.m4a" do not
collide and a re-upload is fetched again.

**Start time.** Drive's `modifiedTime` becomes the local mtime, and
`started_at()` subtracts the duration as it does for every other inbox. An
upload made right after Stop is within a minute of the true end; an upload
made hours later is not, and the leading-timestamp filename rule still wins
if the user names the file.

**Relation to "personal tool first".** This is the first feature that exists
for other users rather than for Ari. It does not add users, auth or a UI; it
adds one more inbox to a pipeline that already has three. The locked decision
stands.
