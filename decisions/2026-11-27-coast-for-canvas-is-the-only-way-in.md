---
title: Coast for Canvas is the only way to connect Canvas, so setup needs Chrome on a computer
date: 2026-11-27
status: accepted
owner: Ari
---

# Coast for Canvas is the only way in

## Decision

Ari, 2026-11-27, after walking setup himself: the Canvas personal access token is too technical, so Coast stops
offering it. **Coast for Canvas**, the Chrome extension (decision 2026-10-12), is the one way a new student connects
Canvas. This supersedes locked decision 1 of CLAUDE.md ("Canvas personal access token, not OAuth") for new students,
and the token clauses of 2026-11-26 (the token under **The extension didn't work? Use a token** in Chrome, and first
in any other browser).

1. **Setup offers the extension alone.** In Chrome on a computer: **Add Coast to Chrome**, or **Already added?
   Connect**. Any other browser is told: Coast connects to Canvas through its Chrome extension, so it needs Chrome on
   a Mac or PC; open usecoast.app in Chrome on your computer. No page, guide (`setup.md`, `muse.md`) or whoami step
   offers a token.
2. **Phones cannot sign up.** `/signup` on a phone shows only "Start Coast on your computer". A student who signs up
   from their chat on a phone (the chat's Connect page is the sign-up) is stopped at setup the same way until Canvas
   is linked. Signing in on a phone stays open for an account that exists, and once Canvas is linked Coast works in
   the chat on any device. Detection is the user agent (Mobile, Android, iPhone, iPad, CriOS); an iPad asking for the
   desktop site is not caught, and the Canvas step still sends it to Chrome on a computer.
3. **Students already on a token keep running.** Their token syncs until Canvas refuses it or it nears its end.
   Then setup, the Inbox and whoami's `canvas_token` rule ask for the extension, not a new token.
4. **`POST /onboarding/canvas` stays, unoffered**, like `/canvas/click` (2026-10-04): the test harness and the local
   sandbox connect students through it. Nothing a student sees links to it.
5. **The landing page says it**: under the hero, "Set up in Chrome on a Mac or PC. Then use it in your chat
   anywhere."; step 1 of the three steps, "In Chrome on a Mac or PC, sign in with Google, then add Coast to Chrome."

Verified 2026-11-27: Chrome on Android and iOS installs no Web Store extensions; desktop Chrome does. Edge, Brave and
Arc on a computer usually install from the Chrome Web Store but are untested, so the pages name Chrome only.

## Why

Making a token is a trip through Canvas settings, a copy and a paste: the most technical step left in setup, and
schools such as YU and Miami refuse or limit it anyway. The extension needs two clicks in the store and nothing
pasted.

## Cost

A student with only a phone, a tablet, Safari, Firefox or a school Chromebook that blocks extensions cannot use
Coast. Coast reads Canvas only while the student's Chrome runs and is signed in to Canvas.
