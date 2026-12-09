---
title: "The page no longer records: the in-page recorder is deleted"
date: 2026-10-02
status: accepted
owner: Ari
---

# The page no longer records

Ari, 2026-10-02, approving R1 of the less-server-code plan
(`00-inbox/2026-10-02-coast-inside-claude-probe-plan.md`): "approved, start
with R1 and slice 0".

Supersedes [The Coast page records a lecture on a laptop, and never on a phone](2026-09-17-the-page-records-on-a-laptop-and-never-on-a-phone.md)
and [A busy transcriber is waited for with the audio kept](2026-09-17-a-busy-transcriber-is-waited-for-with-the-audio-kept.md),
and the recordings cap in [The security pass](2026-09-17-the-security-pass-limits-by-visitor-locks-the-image-and-caps-recordings.md).

**Context.** The recorder was built on 2026-09-17 and never switched on:
`COAST_GROQ_API_KEY` is not among Fly's secrets (`fly secrets list`,
2026-10-02), so no student has seen the button. Since 2026-09-29 a lecture
arrives as text, by Send to Coast or the paste box. The goal Ari set is less
code to keep working, and this was 238 lines of source, four routes, a
script, and 265 lines of tests for a path nobody could reach.

**Decision.**

- `recorder.py`, `POST /record/start`, `POST /record/{id}/chunk`,
  `POST /record/{id}/finish`, `GET /record/{id}`, Today's Record bar, its
  script and styles, `COAST_GROQ_API_KEY` and the twelve-a-day limiter are
  deleted, not switched off.
- The privacy policy no longer says audio is sent to Groq, because none is.
  Groq leaves the list of services Coast uses.
- A lecture reaches Coast as text: Send to Coast, the Upload page, or the
  laptop helper, which still transcribes on the student's own machine.

**Not changed.** `/helper/transcript`, `/helper/lecture`, the Upload page,
and the retired local build's `src/coast/transcribe.py`.

**Cost.** A student with a laptop and no phone transcript has to transcribe
elsewhere and paste. If recording comes back, it comes back as a new
decision.
