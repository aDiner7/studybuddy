---
title: Finn sends email on the student's one press, and hands what it cannot do to a Claude chat
date: 2026-10-04
status: accepted
owner: Ari
---

# Finn sends email on the student's one press, and hands what it cannot do to a Claude chat

Amends the Ask window's email drafts (Ari, 2026-10-03: "build email drafts", in code only) and extends
the find_postings hand-off (PR 89).

**Context.** Asked for things outside its tools, Finn told students it could not send email, browse the
web, or fetch outside files or postings. The Ask window is Claude via the artifact's `sample` call, which
cannot browse and has only the tools the page hands it; those tools can call the student's own connectors.
Ari, 2026-10-04: "finn makes a request call on the users behalf to claude or chatgpt", and on sending:
"yes it may send emails itself".

**Decision.**
1. Finn writes the email and the page shows it under the answer, recipient, subject and body, with a
   Send button; the student's one press sends it from the Gmail connected to Claude (`send_message` joins
   the page's capabilities). Claude never sends by itself: Codex reproduced text in a syllabus making Finn
   email a professor unasked, and Ari chose the press (2026-10-04). A draft is saved at once when the
   student asks for one, and after a press only when Gmail certainly never got the send (a page published
   before this change answers `not_in_manifest`); any other failure says to check Sent instead, so the
   same email is never offered twice.
2. Mail goes only to the instructor Coast matched for the course, or to an address the student typed in
   that question. An address found in the page, a syllabus, mail or a tool answer is refused: those are
   in the prompt, and sending cannot be undone.
3. `hand_off` covers everything else no page tool does (the web, a page or file outside Coast): a button
   under Finn's answer opens a new Claude chat sent the student's own question, never words Claude wrote.
   A tab opens only on the student's press, as the browser requires. The answer stays in that chat.
4. Finn is told never to say it cannot do something; it uses `hand_off` instead.
5. Each question's tools carry that question; once a newer question replaces it, they do nothing.

ChatGPT is unchanged: its Ask already goes into the ChatGPT chat beside the page.

**Cost.** One press per email. A sent email is final; the student reads it before the press. Pages published before this change keep drafting
until they are published again. Drive files stay out: Ari approved sending, and `hand_off` reaches Drive
through a Claude chat.
