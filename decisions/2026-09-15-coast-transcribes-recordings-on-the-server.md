---
title: Coast transcribes recordings on the server; the local helper becomes the opt-out
date: 2026-09-15
status: accepted
owner: Ari
---

Ari, 2026-09-15. Supersedes the cost half of
`2026-09-07-recordings-are-a-local-helper-only.md`; keeps its privacy half
as an opt-out. Builds on this morning's
`2026-09-15-the-hosted-helper-pulls-recordings-from-drive.md`.

**Why it is reopened.** The helper asks a student to download a `.py`
file, install ffmpeg, install whisper.cpp, download a model, export two
environment variables and leave a terminal open. Six steps, of which the
token was the smallest. A trial student does not finish that list, so
recordings return zero hours a week to everyone who is not Ari. Making
the token easier fixes step five of six.

**What.** The night pulls the student's new recordings from
`Coast / Voice recordings` in their own Drive, transcribes them through
Groq's `whisper-large-v3-turbo`, and hands the text to the same
`helper.receive()` that places it by time and stages the note. The
student installs nothing: they save the recording to the Drive folder
after class, which the shipped iOS shortcut already does, and the notes
are there in the morning.

**Audio is handled and never kept.** Each file is downloaded to a
temporary path, transcoded to 16 kHz mono, sent, and deleted in the same
job, whether it succeeded or failed. Audio is never written to the
database, the nightly backup or object storage. What Coast stores is what
it stored before: the transcript. The 2026-09-07 line "Coast never stores
audio" still holds and is now worth saying precisely — Coast transcribes
and discards.

**Cost, checked 2026-09-15.** Groq `whisper-large-v3-turbo` is $0.04 per
audio-hour synchronous, $0.02 batch (50% off, 24h-to-7d window, which the
night already is). A heavy semester of 200 lecture-hours is $4-8 against
$60 of revenue — 7-13%. The 2026-09-07 rejection was correct against
OpenAI's $0.36/hr, which would have been $72 and more than the price.
Deepgram Nova-3 at $0.0043/min ($0.26/hr) was checked and is 6x too dear.
A per-student ceiling of 40 audio-hours a month caps a runaway uploader;
over it, files wait and Ari is told.

**The privacy trade, stated plainly.** The audio passes through Groq,
which by contract does not train on it and by default retains nothing
beyond troubleshooting logs; zero data retention is enabled in Data
Controls. That is a real change from "the audio never leaves your
machine", so Settings says it in one sentence, and the local helper stays
shipped and supported for a student who wants the old guarantee. The
helper is now the opt-out, not the only road.

**Limits.** Groq caps a request at 100MB, so an hour transcoded to 32
kbps mono (~15MB) is comfortable and a long lab is chunked at fixed
boundaries and concatenated before placement — `started_at` and duration
are computed from the whole file as today, so nothing downstream changes.
A grant older than `drive.readonly` still answers 409, and that now
blocks the feature rather than one optional script, so the reconnect
prompt in Settings matters more than it did this morning.

**What does not change.** The Drive folder, the readonly scope, the
tracking of files by Drive id, the by-time placement, the staged notes
item, and the rule that nothing in Drive is moved, renamed or deleted.
