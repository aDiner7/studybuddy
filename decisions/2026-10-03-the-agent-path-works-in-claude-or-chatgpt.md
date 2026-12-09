---
title: "The agent path works in Claude or ChatGPT, by the student's saved choice"
date: 2026-10-03
status: accepted
owner: Ari
---

# The agent path works in Claude or ChatGPT, by the student's saved choice

Amends *Setup happens inside Claude, and Claude keeps the calendar* and *Canvas comes first in setup in
Claude* (2026-10-02): for a student on the agent path, "Claude" now means their chat app.

## Decision

- **Which app is the saved choice** (Ari): the `agent` preference, ChatGPT if they picked it and Claude
  otherwise (`agentpath.app`). Setup on the site happens before anything connects, so a saved choice is
  the only signal there, and one rule serves everywhere. Every student already set up in Claude is
  served exactly as before.
- **Setup:** the step after Canvas is *Add Coast to your chat app*, with a Claude/ChatGPT picker (no Muse:
  its chat has no page) that swaps the steps without a reload. ChatGPT's steps are the existing Create MCP
  App how-to, then *Open ChatGPT and set me up* (`chatgpt.com/?q=`). The questions page and the calendar
  line name the chosen app.
- **Today:** the Ask and Run links and the Upload note follow the chosen app (`dashboard._agent`).
- **The agent:** `initialize` and `whoami` read the choice. In ChatGPT the dashboard and set-me-up text
  says call `show_dashboard`, connect Gmail and Google Calendar in ChatGPT's settings; Claude's text
  is unchanged.
- **Nightly:** a ChatGPT agent's schedule is a scheduled task asked for in a chat, with the same task
  text (Ari). Untested with Coast's tools; Claude's routine stays folded beneath it.

## Not verified

Real ChatGPT end to end: the set-me-up prompt, show_dashboard's page, Gmail and Google Calendar reached
in that chat, and a scheduled task calling Coast.
