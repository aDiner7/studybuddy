---
title: Extension first: install Coast for Canvas, sign up on the page it opens, then open the chat once
date: 2026-11-27
status: accepted
owner: Ari
---

# Extension first

## Decision

Ari, 2026-11-27, from `00-inbox/2026-11-27-extension-first-onboarding-spec.md` (part A). Builds on 2026-11-27
(Coast for Canvas is the only way in). Supersedes the order of 2026-11-26 (chat-first is the only way in), item 1
(/signup starts in a chat) and item 4 (Back to <chat> as the only exit after Canvas). Items 2, 3 and 5 stand.

1. **Landing and /signup lead with Add Coast to Chrome** on Chrome on a computer: a link to `/canvas/ext/start`
   that signs a press for no student (30 minutes, cookie `coast_ext_intent`, path `/canvas/ext`) and opens the
   store. A link, not a post: the press can only reach an account made after it (item 3), so a link planted
   elsewhere connects nobody's older account, and a signed-in visitor's press stays setup's CSRF post.
   /signup keeps **Already have Coast? Sign in**. Phones and other browsers: as 2026-11-27.
2. **The page the extension opens is the sign-up.** `/canvas/ext/connect`, signed out, goes to Google and back. The
   sign-up skips Google's account chooser (`prompt=select_account` dropped there only); Sign in and Use another
   account keep it. Drive (`drive.file`) stays at sign-in.
3. **A landing press binds only to a new account.** It becomes the student's press if the account was created
   within its 30 minutes, then Connect goes by itself as 2026-11-26 item 3. An older account, a used, forged or
   run-out press, gets the Connect button.
4. **After Canvas is read, the three chats.** With no chat connected, the connected page shows **Open Muse** (main),
   **Use Claude**, **Use ChatGPT**, each a post to `/chat/open` (decision 2026-11-27, Open Muse is the Connect
   press), and one line: "Next: Muse opens with your setup message. Press send and Coast sets
   up your classes." With one connected it keeps **Back to <chat>**. The extension never opens the chat by itself:
   the page stays so the student sees the classes arrive (Ari, 2026-11-27).
5. **ChatGPT's form guide sits on the connected page**, under Use ChatGPT (from `feat/chatgpt-form-steps`).
6. `setup.md`, `muse.md` and whoami's `setup.next` describe this order. A student who starts in a chat anyway is sent
   to step 1 by whoami.

## Why

Installing first means Coast has the account and Canvas before the chat is opened, so the chat is visited once and
the agent starts on the first message: about 8 clicks for Muse against 13 chat-first.
