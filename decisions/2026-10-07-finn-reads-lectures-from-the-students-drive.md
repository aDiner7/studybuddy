---
title: Finn reads lectures from the student's Drive
date: 2026-10-07
status: accepted
owner: Ari
---

## Decision

A lecture reaches Coast through the student's own Google Drive, read by their
agent, not through Coast's server. Voice Memos records and transcribes on the
phone. The student copies the transcript and runs the Lecture to Drive
shortcut (`tools/lecture-to-drive.shortcut.plist`), which saves it as a PDF to
`Coast / Voice recordings` through the share sheet. In each run, after the
mail step, the agent lists that folder with the student's Drive connector,
reads each new PDF or Google Doc, writes one note and quiz, and files it
through coast_write `lecture_notes`, naming the Drive file.

Coast keeps the Drive file's id, never the text. Each file is its own note,
keyed on the id, so two lectures on one subject are two notes and the table's
unique key files a file once however runs overlap. coast_read `lectures_filed`
lists the ids so a run opens only new files; the step lists the whole folder,
with no window that could drop a file that read empty at first.

Coast, not the agent, says which class a lecture is: coast_read
`lecture_class` takes the file's Drive createdTime and answers the class that
ended last before it that campus day, by the student's timetable. When no single
class did, it answers none and lists every class, and the agent chooses by the
lecture's subject or files nothing (Ari, 2026-10-07; get_calendar starts today
and could not place yesterday's lecture, Codex).

## Why

Ari's constraints, 2026-10-07: the easiest and most automatic route for the
student, written on the student's own plan, and costing Coast nothing.
Transcription is Apple's, on the phone, free. Writing is the student's agent.
Coast needs no Drive scope (the restricted `drive.readonly` stays dropped,
2026-10-01), no Groq key, and no token in the shortcut.

Checked on Ari's account the same day: the connector lists the folder, reads a
75-minute transcript PDF made by the shortcut whole (about 11,900 words), and
cannot read the `.m4a` itself. A PDF read a minute after its upload came back
empty, so the agent leaves an empty file for the next run.

## What it costs

Two taps after each lecture (Copy Transcript, run the shortcut) plus picking
the folder in the share sheet. iOS has no trigger for a new voice memo, so
nothing removes that tap. Claude does not accept audio (checked 2026-10-07).

## Not decided here

Whether the in-chat path (paste a transcript into Claude, PR 60) stays offered
beside this one; it does for now.
