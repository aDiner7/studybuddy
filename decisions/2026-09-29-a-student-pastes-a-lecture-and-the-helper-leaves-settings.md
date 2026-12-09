---
title: A student pastes a lecture's transcript, and the laptop helper leaves Settings
date: 2026-09-29
status: accepted
owner: Ari
---

# A student pastes a lecture's transcript, and the laptop helper leaves Settings

**Decision (Ari, 2026-09-29).** Settings has a "Paste a lecture" box: the
student picks the class and the date and pastes the transcript their phone
already made. Coast files it through `helper.store`, the storing half of
`helper.receive`, and the night stages "Lecture of <date>" notes from it as
it does for any recording. The laptop helper moves under a fold, "Using the
laptop helper instead". Its token, download and routes are unchanged.

**Why.** Every way into Coast for a lecture needed Python, ffmpeg and
whisper.cpp (the helper), Ari at a terminal (`import_local`), or a Groq key
that is not set (the Record button). Ari: "students can't download helper
py, this isn't realistic." Voice Memos transcribes a recording on its own:
Ari checked on his iPhone on 2026-09-29. So the student needs to install
nothing, and Coast pays for nothing.

**The rules.**

- The student picks the class, so nothing is placed by time and there is no
  409. The class that ended last today is preselected; before any has ended
  it asks "Which class?".
- A paste has no length of audio, so the faint check cannot apply. A floor
  of 150 words stands in (`PASTE_WORDS`, about a minute of lecture). The
  ceiling is the helper's own 400,000 characters.
- No daily cap. The twelve-a-day limit on the Record button exists because
  each recording is paid Groq time. A paste costs nothing, and a student
  catching up on weeks of lectures would hit it. Identical text is one row.
- A course that is not the student's active one, or a date that does not
  parse, stores nothing and says so. An expired account is read-only here too.
- This term's class wins over last term's of the same code. Two current
  classes sharing a code (a lecture and its lab) file nothing and say so,
  here and on `/helper/transcript` (a 409), rather than guess (Codex, three
  passes, 2026-09-29).
- Whisper's bracketed markers no longer nest (`transcribe._MARKER`): an
  unmatched "[" made the word count quadratic on a pasted text.

**Supersedes** `2026-09-15-coast-transcribes-recordings-on-the-server.md`.
Its mechanism, the night pulling the Drive inbox and transcribing through
Groq, was never built: the inbox is read only by the helper through
`GET /helper/drive` (checked 2026-09-29). For now, the paste box is how a
lecture reaches Coast without an install. The Record button
(2026-09-17) stays built and switched off.

**Not done.** The student cannot see a filed lecture's text, move it to
another class or delete it. The one-tap version, a "Send to Coast"
shortcut that posts the copied transcript, is a separate plan.
