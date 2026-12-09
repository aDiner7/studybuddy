---
title: Send to Coast posts the transcript the phone already made
date: 2026-09-29
status: accepted
owner: Ari
---

# Send to Coast posts the transcript the phone already made

**Decision (Ari, 2026-09-29).** One signed iPhone shortcut, "Send to
Coast", is served from Settings, Recordings. After class the student copies
the Voice Memos transcript and runs it. The shortcut posts the text to
`POST /helper/lecture` under the helper token, asked once on install. It
shows the student's classes, the student picks one, and it posts again. A
notification then says where the lecture was filed. It uses the same rules
as the paste box (`helper.paste`): a 150-word floor, a 400,000-character cap,
one of the student's active classes, and today's date unless another is sent.

**Why.** Apple does not let a shortcut read Voice Memos' transcripts or drive
Voice Memos. A shortcut that records is reported to stop when the screen
locks, and transcribing from the share sheet stalled (`tools/README.md`,
2026-09-16). So the phone records and transcribes, and the shortcut only
sends text: two taps after class and no install beyond the shortcut.

**The rules.**

- The class is always picked from the list; nothing is placed by time. The
  class that ended last today is listed first.
- Every answer is a 200 carrying `choices` or `message`. A bad token is a 401
  that also carries `message`. The shortcut never branches on a status code.
- The helper token is the credential. Settings shows the shortcut first,
  then New token. The laptop helper, which takes the same token, stays
  under its fold.
- Identifiers and serialisations are taken from Apple's gallery shortcuts
  and Cherri's source, never from memory (`tools/README.md`).

**Supersedes** `00-inbox/2026-09-28-apple-transcribes-plan.md`, a draft never
approved. It recorded inside the shortcut and assumed that keeps going with
the screen locked.

**Not verified.** A run on an iPhone: the steps connecting, the class list,
the notification, and a 50-minute transcript surviving the clipboard.
