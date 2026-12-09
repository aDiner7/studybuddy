---
title: A busy transcriber is waited for with the audio kept, up to two hours
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17. Supersedes one sentence of this morning's
`2026-09-17-the-page-records-on-a-laptop-and-never-on-a-phone.md`: "Groq is
asked three times (5 s and 30 s apart) ... before the lecture is given up",
and its "deleted when the transcription ends". Everything else there stands.

**Why.** Groq's free tier, read from its rate-limits page today, is 7,200
audio-seconds an hour and 28,800 a day for `whisper-large-v3-turbo`, on one
key shared by every student. Two 75-minute lectures ending in the same hour
are 9,000 seconds. The second was answered 429, retried for 35 seconds, and
then deleted, because the audio went either way. A rate limit is the one
failure that fixes itself if you wait, and it was costing the whole lecture.

**What.** The three quick tries stay for a blip: a 5xx or a dropped
connection. Still down after them is `Busy`. A 429 is `Busy` at once, with
no quick tries, because Groq has said when to come back and every early ask
uploads the whole file again. `Busy` carries `retry-after` clamped to between
one and fifteen minutes (five when Groq names none). `file` keeps the
audio, marks the recording `waiting`, sleeps, and asks again, for up to two
hours of waiting in all: long enough to outlast the hourly window. The page
says "The transcriber is busy. Coast has the recording and will keep
trying; you can close this tab", and gives the button back for the next
class. Any other refusal (a bad key, a file Groq cannot read) still fails at
once: waiting would not change the answer.

**When the two hours run out** the audio is deleted, the recording is
`failed`, and Ari is told through `alert.send` (COAST_ALERT_URL): the course,
the student's id and when it began, never a name or the text. The student
has closed the tab by then and sees nothing, which is the cost of letting
them leave; the alert is how it gets noticed.

**What this does to "never kept".** Audio can now sit in the web machine's
temp dir for up to two hours after Stop, not seconds. Still never the
database, the backup or object storage, still deleted on every path, still
gone on a restart. The privacy page says "within a few hours if Groq is too
busy", a few because each ask can itself take minutes on top of the waits.

**The day-old sweep was weaker than the page said.** A recording never
stopped was deleted "after a day at the next Start", which on a quiet week
is no promise at all. The sweep now also runs whenever a dashboard is
opened, and the privacy page says a recording never stopped is deleted
after a day.

**What it does not fix.** A single recording longer than two hours is over
the free tier's hourly allowance by itself and can never be taken there; it
waits two hours and fails. The answer to that is a card on the Groq account
(the paid tier's limits are far higher, at $0.04 the audio-hour), which
should be in place before anyone but Ari records. A restart still loses
whatever is waiting. Each waiting recording holds one worker thread asleep;
those are the forty threads that also serve the pages, so at most eight
recordings wait at once and a ninth is given up immediately, with the alert,
as every one was before today. At the trial's size that never happens; at a
hundred students this wants a queue the worker drains instead.
