---
title: Setup on a phone recommends a computer, and shows Claude's phone steps
date: 2026-10-14
status: accepted
owner: Ari
---

Ari, 2026-10-14: a student signing up on a phone or tablet must be told a computer is recommended, and
onboarding must say what to do on the phone, with clips.

Walked on Ari's iPhone through iPhone Mirroring the same evening:

- **Claude** adds Coast at claude.ai in Safari: Customize > Connectors > Add > Add custom connector, the same
  form as on a computer. The Claude app's own way is in beta (support.claude.com), so the steps say Safari or
  Chrome, not the app. Filmed as `agent-claude-phone.mp4`, stopping before Continue.
- **ChatGPT** cannot. Its mobile site's Add menu has Create plugin (a chat that hands off to the app) and
  Upload plugin, no Add custom MCP server, and Settings has no Developer mode. OpenAI's help page says custom
  MCP servers are "web only" and that Developer mode is no longer needed first (help.openai.com, read
  2026-10-14). So ChatGPT's phone line says to do that one step on a computer.

On a touch screen (`hover:none` and `pointer:coarse`) the signup page and the Add Coast step lead with the
recommendation, Claude's intro and clip swap to the phone ones, and ChatGPT's steps open with the
computer line. The query guesses at the device, so the steps beside it work either way. The Developer mode
sentence is gone from ChatGPT's steps and setup.md, and ChatGPT's clip is re-recorded against the live menu
(`agent-chatgpt.mp4`), replacing the one dropped on 2026-10-09.

Amended the same evening: Ari's friend added Coast to ChatGPT from an iPad after turning on Developer mode,
probably in Safari, which shows full sites (reported, not walked; no iPad here, so not filmed). Every touch
screen gets one ChatGPT note: a phone cannot, an iPad has worked in Safari, otherwise a computer. A width split
between phone and iPad was tried and dropped (Codex pass 4: a sideways iPhone and an iPad in Split View land
on the wrong side). Developer mode returns as a conditional fallback: if Add lacks Add custom MCP server and
Settings has the switch, turn it on; if neither, use a computer.
