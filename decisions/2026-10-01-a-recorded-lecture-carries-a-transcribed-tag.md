---
title: A recorded lecture carries a Transcribed tag
date: 2026-10-01
status: accepted
owner: Ari
---

## Decision

Ari, 2026-10-01: "lets add a transcribed note tag to notes that come from
transcription ... a nice visual tag that says so". Shown three mockups (a
quiet pill beside the title, an accent pill beside the title, a tag under the
date), he chose the accent pill beside the title.

- **What.** On a class's Lecture notes, a note written from the student's
  recording has a pill after its title: a microphone and "Transcribed", the
  accent's ink on a 10% wash of the accent (4.5:1 in the light theme).
- **It replaces the words.** The row's dim "from your recording" goes; the row
  says it once.
- **Same flag.** `from_lecture` on the chapter, as before. No new data.
- **A long title** is cut short before the tag is, where the title is one
  line; on a phone the title wraps and the tag follows it.

## Not changed

Today's last-lecture line and the weekend quiz still say "(from your
recording)" in words. The Week summaries rows carry no tag.
