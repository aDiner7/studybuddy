---
title: "Do my work in ChatGPT is a message in the chat"
date: 2026-10-03
status: accepted
owner: Ari
---

# Do my work in ChatGPT is a message in the chat

Amends *The Coast page opens in ChatGPT, through one new tool* (2026-10-03), which left Do my work for later.

## Decision

- ChatGPT's page cannot ask the model, so it cannot write the work itself as the page in Claude does
  (`claude-runner.js`). In ChatGPT, Run Finn now sends Coast's run prompt (`RUN_NOW_PROMPT`, carried
  on the button as `data-ask`) into the current chat with `sendFollowUpMessage`, and ChatGPT runs the
  usual loop with Coast's tools: whoami, list_work, each item, report_run.
- A link on the page that would open a new ChatGPT chat with an ask (`https://chatgpt.com/?q=`) sends
  that ask into this chat the same way.
- Mail and calendar need nothing on the page: Coast's standing instructions already have the agent
  read school mail and, on the agent path, keep the calendar. Whether ChatGPT reaches the student's
  Gmail and Google Calendar in that chat is untested.
- Claude's page is unchanged: the click is taken only under `window.openai`.

## Not covered

The first-run ask to schedule a nightly task (the in-page button carries the plain run prompt), and
setup and instruction wording that names Claude (step 4).
