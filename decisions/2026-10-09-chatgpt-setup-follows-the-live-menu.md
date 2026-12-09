---
title: ChatGPT setup follows the menu as walked on 2026-10-09
date: 2026-10-09
status: accepted
owner: Ari
---

# ChatGPT setup follows the menu as walked on 2026-10-09

Supersedes the Developer mode line of *ChatGPT runs hourly overnight, and Coast is added on a
computer* (2026-10-05), and its menu path, which that entry called unconfirmed.

## What was seen

On Ari's Plus account, 2026-10-09, in a browser: Plugins, **Add** at the top right, then **Add
custom MCP server** (beside Create plugin and Upload plugin archive). The form takes Name,
Connection (Server URL), Authentication (OAuth), an "I understand and want to continue" tick, and
**Create as a plugin**. That button went straight to Coast's "Connect ChatGPT to Coast?" page, with no
Continue to Coast step; after Connect ChatGPT, "Set me up with Coast." in a new chat called Coast,
drew Today in the chat and offered five hourly overnight runs. No settings page mentions Developer
mode. The test plugin was uninstalled afterwards.

## Decision

- The setup page's ChatGPT steps are those four: Add custom MCP server, name and address, OAuth and
  Create as a plugin, Connect ChatGPT.
- Developer mode stays as one fallback sentence: if Add has no Add custom MCP server, turn it on
  first. Ari's account may have had it on from before, so a fresh Plus account is unconfirmed.
- /how-it-works says ChatGPT Plus or Pro, without Developer mode.

- The `agent-chatgpt` clip, recorded 2026-09-30 against the old menu, is taken off the steps
  (Codex, same day: video and text disagreed). It returns once re-recorded; the asset stays served.

## Not covered

Re-recording the ChatGPT clip.
