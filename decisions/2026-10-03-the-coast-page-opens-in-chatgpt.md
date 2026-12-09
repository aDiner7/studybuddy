---
title: "The Coast page opens in ChatGPT, through one new tool"
date: 2026-10-03
status: accepted
owner: Ari
---

# The Coast page opens in ChatGPT, through one new tool

Amends *A tool list that never has to change* (2026-10-02) with one exception: `show_dashboard`.

## Decision

- ChatGPT draws an app's page only when a tool that carries its template is called
  (`_meta["openai/outputTemplate"]`). No `what` behind the two doors can carry one without every
  `coast_read` drawing the page, so one read-only tool is added: `show_dashboard`. Its answer is
  one line; ChatGPT draws the page above it. Ari chose this over reusing `get_today`, which would
  draw the page whenever any run read Today.
- The page is the shell Claude publishes (`static/claude-dashboard.html`), served as the MCP
  resource `ui://coast/today.html` (`text/html;profile=mcp-app`), with empty CSP allowlists
  because the stylesheet and fonts are inline. One shell, two hosts: under `window.claude` it runs
  as before; under `window.openai` it calls `coast_read` and `coast_write` with `callTool`, opens
  outside links with `openExternal`, and asks for full screen on load.
- `coast_read` and `coast_write` carry `openai/widgetAccessible`. Only ChatGPT's own keys are
  added, no MCP Apps `ui` key, so Claude is served exactly as before.
- The agent-path switch still gates every page and form behind the doors.

## Not yet (steps 3 and 4 of the ChatGPT port)

Do my work on the page (ChatGPT's page cannot ask the model; the button will send a follow-up
message instead), Gmail and calendar sync from the page (ChatGPT's page reaches only Coast's
tools), and setup wording that names Claude.
