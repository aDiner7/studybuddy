---
title: Chat-first is the only way in, Canvas connects by itself in Chrome, and setup sends the student back to their chat
date: 2026-11-26
status: accepted
owner: Ari
---

# Chat-first is the only way in

## Decision

Ari, 2026-11-26, from the onboarding rework (counted at 10 to 17 clicks, 4 to 5 tabs and 2 to 3 sign-ins before the
first notes; the target is 7 clicks, 1 new tab, 1 sign-in). Five items were built in one branch:

1. **/signup starts in a chat.** It is no longer the Google sign-in alone: it opens with **Start in Muse** as the
   one main button, then **Use Claude** and **Use ChatGPT**, with a small **Sign in** for a returning student. The
   chat's Connect page is the sign-up (it already was, 2026-11-23). Supersedes the /signup clauses of 2026-11-24
   (Google sign-in alone). Muse is the default on the front door (Ari's answer, 2026-11-26); the three chats stay
   equal in what Coast does.
2. **No questions step on the site.** `Guided.order` is Canvas then the agent for a student off the agent path too
   (the agent path was already Canvas then the chat). The goal and study time keep their defaults, changed in Settings.
3. **Canvas by the extension, in Chrome, with no second click.** **Add Coast to Chrome** is a post with the
   session's CSRF token: it remembers the press for 30 minutes (cookie `coast_ext_intent`, path `/canvas/ext`), signed
   for that student and their school's Canvas, then opens the store. The Connect tab the extension opens at install
   sees the press and submits itself once, while it is fresh and the extension is present; the consent text still
   shows, and the post carries the press, which must still be valid (Codex gate pass 1): a used, run-out or other
   account's press is asked again, never issued. Connect clears the mark. The token moves under **The extension
   didn't work? Use a token** in Chrome. In another browser the token stays first (Ari, 2026-11-26), so the
   2026-11-24 two-cases layout stands there. The listing itself (`COAST_EXTENSION_URL`) is set only after 0.3.3 is
   live in the store: Ari publishes, then the secret is set.
4. **Back to the chat.** Once Canvas is read, the page after Connect and the "You're set" page offer
   **Back to <chat>**, which opens it with **Set me up with Coast.** typed in (Muse `?prompt=`, Claude and ChatGPT `?q=`).
5. **One source for the guides.** `muse.md` ends with `setup.md`'s text from the `<!-- shared -->` marker on, put in
   at `{shared}`. Both carry the rework doc's copy, minus the lines that need items 4 and 5 of the rework (setup
   saved from defaults after the first run, nightly on by default). Those remain Ari's to decide, and the guides
   describe today's behaviour until he does.

## Why

Every paste and every page beyond one exists because two systems are not joined. Signing up is a side effect of the
chat's Connect, the extension reads Canvas so nothing is carried, and one button closes the loop back to the chat.

## Kept

The Connect (consent) press on Coast's OAuth page: `/oauth/register` is open, so approving without it would hand
tokens to any registered client. /signup stays for direct links.
