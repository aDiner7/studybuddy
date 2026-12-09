---
title: The Coast page records a lecture on a laptop, and never on a phone
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17. Adds a second way in beside the Drive inbox
(`2026-09-02-google-drive-is-the-recording-inbox.md`), which stays. It is the
first built piece of `2026-09-15-coast-transcribes-recordings-on-the-server.md`
and restates one sentence of it.

**What.** Today carries a class menu and a Record button. The browser's
`MediaRecorder` records speech at 16 kbps and posts a 30-second slice at a
time to `/record/{id}/chunk`, in order, retried until it lands, so a closed
lid or a dropped network loses a slice and not the class. At Stop the server
sends the one file to Groq `whisper-large-v3-turbo`, as it arrived (Groq
takes webm and mp4; nothing is transcoded, and no ffmpeg joins the image),
and the text goes through the same `helper.receive()` as a helper's
transcript. The student installs nothing, connects nothing and leaves Drive
out of it: no shortcut, no `drive.readonly` re-consent.

**The class is known, not inferred.** The menu opens on the class in session
(or starting within fifteen minutes), the student can change it, and
`receive` files under that choice. A page left open since breakfast proves
nothing about ten o'clock, so each class carries today's sessions and the
script picks again at the click; with no class in session and no choice made
it asks "Pick the class first" rather than file a lecture under the wrong
course. `started_at` and the duration are the
server's own clock at Start and Stop, never the browser's.

**Why not on a phone.** iOS Safari suspends a page's microphone when the
screen locks or the student switches apps, and a web page cannot ask for
background audio; only a native app can, which is why Voice Memos keeps
recording in a pocket. The Screen Wake Lock can hold the screen on, but that
is seventy-five minutes of a lit phone with Safari in front, and answering
one text ends the lecture silently. A recorder that loses the class without
saying so costs more hours than it returns, so the section is hidden on a
touch screen (`hover: none` and `pointer: coarse`, no user-agent sniffing)
and the phone's road stays the Voice Memos shortcuts and the Drive inbox.
The iOS behaviour is from documentation and memory, not from a test on a
phone; if it is ever reopened, the first step is ten minutes with a real
iPhone, a locked screen and this page. A native app is the only real fix and
is not on the table.

**Audio is held for the lecture and never kept.** The 2026-09-15 line was
"downloaded, sent and deleted in the same job". Here the slices sit in one
file in the web machine's temp dir while the class runs, because they have
to be one file before Groq can read them. It is deleted when the
transcription ends, succeeded or failed, and anything a closed tab left
behind is deleted after a day at the next Start. Never the database, the
backup or object storage. Fly's root disk does not survive a restart, so a
deploy during a lecture loses that lecture; deploy outside class hours.

Because the audio goes either way, Groq is asked three times (5 s and 30 s
apart) on a 429, a 5xx or a dropped connection before the lecture is given
up, and a Stop the page sends twice is transcribed once.

**Two web machines.** The recording's id begins with the Fly machine that
holds the file, and a slice that lands on another machine is answered with
`fly-replay: instance=<id>`. Slices are about 60 KB, under Fly's 1 MB replay
limit.

**Limits.** 24 MB a recording, which is Groq's free-tier request cap and
about three and a half hours at 16 kbps; the page stops itself at three
hours. `COAST_GROQ_API_KEY` unset, the section is not rendered and
`/record/start` is a 404. The 40 audio-hours a month ceiling of 2026-09-15 is
**not** enforced here: `recordings` holds no duration, and a page records in
real time, so the worst case is one student recording around the clock,
about $29 a month. It belongs with the Drive pull, which can upload faster
than real time and is still unbuilt.

**The privacy page changes with it.** It said the audio never leaves the
student's computer and that Coast sends data to one AI service. Both were
about to be false; it now names Groq and keeps the helper's guarantee for
the helper.

**Still on Ari.** Create the Groq key, turn on zero data retention in its
Data Controls, `fly secrets set COAST_GROQ_API_KEY=...`, and record one real
class on a laptop before telling the trial students: the tests fake Groq and
no test can hold a microphone.
