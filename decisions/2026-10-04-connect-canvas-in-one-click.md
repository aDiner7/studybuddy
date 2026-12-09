---
title: Connect Canvas in one click, with the paste kept for every school the click cannot reach
date: 2026-10-04
status: accepted
owner: Ari
---

# Connect Canvas in one click, with the paste kept for every school the click cannot reach

Adds to locked decision 1 (a Canvas personal access token, not OAuth); it is
still a personal access token, made by the student on their own account.

## What

The Canvas step of setup offers a bookmark, "Connect Canvas", above the paste
steps. The student drags it to their bookmarks bar, opens their Canvas, and
presses it. Its script makes a token with the student's own signed-in session
(`POST /api/v1/users/self/tokens`, purpose Coast, 119 days, the call Canvas's
own settings page makes) and posts it to Coast's `/canvas/click` in a form.
Nobody copies the token, and no chat holds it at any point.

The bookmark carries a code, the student's id, the second it was made and a
random nonce, signed with the server's secret: Coast's session cookie is
SameSite=Lax and does not ride the cross-site post. A code works for an hour,
and once: its nonce is used up by a row in `canvas_click_used` (migration
0089) in the transaction that stores the token. The
origin the press came from only picks the school; the token is proved on the
Canvas Coast has on file for that school, exactly as a paste is. Canvas says
when the token ends, so the press stores `canvas_expires_on`; the paste never
knew it.

## Schools that say no

Decided on the spot by the script, not kept as a list of schools:

| The school's Canvas | The student gets |
|---|---|
| allows tokens and the post (YU, checked 2026-10-04) | one click |
| forbids its page to post a form elsewhere (form-action), or the post never arrives | the token stays in a box on the Canvas page, with a Copy button, to paste into Coast |
| forbids student tokens (Canvas answers 403, status "unauthorized") | told so on the spot; nothing made. The paste fails too: such a school cannot use Coast today |
| signed out, or Canvas slow or erroring | told which, in the same box; never silence, never a guess that the school forbids it |
| unknown to Coast | told Coast does not work with that Canvas yet |
| a phone, or a browser the bookmark cannot run in | the paste steps, unchanged under the button |

A school that forbids student tokens needs a way in with no token at all.
That is its own decision, not made here.

## Why not Claude driving the browser

Only the Claude in Chrome extension can drive a browser, the connector cannot
ask it to, its safety rules forbid it to type a token into a field, and the
token would pass through the chat. Coast's own script does the same presses
with no model in the path.

## Not verified

The script is tested in jsdom against a fake Canvas. Whether it works on a
real Canvas is proven only by a live press.

The page drawn in Claude does not carry the bookmark: it passes through the
connector, and the code is a bearer for an hour. A student who sets up in
Claude has the paste, as before.
