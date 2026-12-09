---
title: Files on announcements are lecture material
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26, after reading canvas-session-mcp (a local Canvas MCP whose live test found an assignment PDF
attached only to an announcement while the Files tab was hidden): "add announcement attachments and
announcement-linked files to the extension's file sweep", then chose both paths, always, as notes items.

A file attached to an announcement, or linked from its text into the same course, is a lecture candidate
for every student, token or extension, whether or not the Files tab is visible, deduped by id and passed
through the same lecture-material filter as any other file. A homework sheet posted only on an announcement
therefore becomes a notes item, not a draft.

Ingest keeps two weeks of announcements, so a file found on one is remembered for the term
(`canvas_snapshots` endpoint `posted_files`, rewritten each night while its course is current and a cache
endpoint for retention). Without that, a chapter would change source a fortnight later with nothing
changed and be staged again (Codex review). For the same reason a listing whose announcements Canvas
refused keeps that course's stored files, as a refused Files or Modules read already does.

A remembered file is asked about again every night and every send: the night re-reads it (the extension's
`/canvas/ext/courses` answer names each class's remembered ids for it to ask Canvas), so an edit is taken
and a file Canvas answers 404 for is forgotten. A 403 (locked, hidden) keeps it remembered and leaves it out that night,
on both paths; a 401 holds it like any other failure (the extension sends nothing), as a locked module file is today, which can restage its chapter. Any other
failure (a 5xx) leaves that file's chapter as it was for the night while new chapters are staged (only a file the
notes would take holds one, never a practice paper); a failed link
with no file name holds the course. A file is forgotten only by a 404 in the class it is remembered under,
and the replay answers a class's file from that class alone. A file Files or Modules already lists is
remembered at the revision they give.

Known gap, accepted: for an extension student, a remembered file edited on a day Canvas refuses the Files
listing is read at its previous revision until Files reads again, as a refused read keeps yesterday's.

The extension resolves these files through the course's own files endpoint, so Canvas itself refuses a file
of another course; the token path already does. Coast for Canvas 0.3.2.
