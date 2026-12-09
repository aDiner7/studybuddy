---
title: A student can start Coast in their chat, and the chat walks them through Canvas
date: 2026-11-23
status: accepted
owner: Ari
---

# A student can start Coast in their chat, and the chat walks them through Canvas

Ari, 2026-11-23: "can we start onboarding in the llm in chat and it guides the user and does everything but copy
and paste the token", then "ok set this up build it go".

Builds on [Coast runs in Muse, ChatGPT and Claude, in the chat, with no dashboard](2026-11-22-coast-runs-in-muse-chatgpt-and-claude-with-no-dashboard.md)
and [The first five minutes ask nothing before the first notes](2026-11-22-the-first-five-minutes-ask-nothing-before-the-first-notes.md).
Supersedes, for the signup page only, "one button, nothing to read" of 2026-09-16: Continue with Google stays the one
main button, and one quiet button below it starts in Muse.

1. **The chat's Connect page is the sign-up.** It already sent a student with no session to Google sign-in, which
   makes the account, and the sign-up trigger (0078) puts a new student on the chat path. So a student can add
   Coast to their chat first and never visit `/signup`.
2. **`/signup` offers "Or start in Muse"**: Muse opened with Coast's prompt, which adds Coast and starts setup.
   Muse only (Ari, 2026-11-24: "keep it ony for msue"): Claude and ChatGPT add a custom connector only from their
   connector settings, never from a chat message (support.claude.com 11175166, help.openai.com 12584461), so they
   keep the setup page's steps after Canvas. A Claude or ChatGPT student who adds Coast first still gets the Canvas
   walkthrough in the chat (item 3).
3. **`whoami` walks the student through Canvas.** While Canvas is not connected, `setup.next` gives the chat the
   steps one at a time: the student's own Canvas settings page (their school's address when Coast knows it),
   + New Access Token, Purpose Coast, the latest expiry, Generate Token, then paste it on `{base}/onboarding`
   signed in with the same Google account; or the Chrome extension where the school has turned tokens off.
4. **The token is never pasted in the chat.** It carries the student's whole Canvas and would sit in the chat
   provider's history. The chat never asks for it. This keeps the rule of 2026-10-02 (Setup happens inside
   Claude) and the Muse guide.
5. **What the chat cannot do:** add a connector in ChatGPT or Claude (the student does that in the chat's settings;
   Muse adds Coast from a message), and paste the token.

The website's own setup stays as it was, for a student who starts there. `/muse.md` and `/setup.md` say a student
may start in the chat.
