---
title: ChatGPT returns to the agent menu
date: 2026-09-29
status: accepted
owner: Ari
---

# ChatGPT returns to the agent menu

Supersedes [ChatGPT leaves the agent menu](2026-09-29-chatgpt-leaves-the-agent-menu.md), from the same day.

**Context.** That decision rested on OpenAI's Help Center page, *Developer mode and MCP apps in ChatGPT*, which lists custom MCP apps for Business, Enterprise and Edu only. After OpenAI's DevDay on 2026-09-29, the developer guide (developers.openai.com, *ChatGPT Developer mode*) lists Plus as eligible, with read and write. The Help Center page was still dated the month before. That evening Ari's Plus account on chatgpt.com showed **Plugins → Add → Create MCP App**, with no Developer mode switch anywhere under Security and login. The app was created against `https://coast-school.fly.dev/mcp` with OAuth. Coast's consent page approved it. A "do my work" run then called whoami, list_work and report_run, and every call returned 200 with no confirmation prompt. The queue was empty, so submit_notes and submit_draft were not exercised.

**Decision.** The setup page's agent menu offers Muse, Claude and ChatGPT again. The ChatGPT steps follow the route seen on Plus: open chatgpt.com/plugins, Add, Create MCP App, paste the address, leave OAuth, tick the risk box, Create, Continue to Coast, Connect ChatGPT. A saved ChatGPT preference shows these steps again instead of Muse's.

**Consequences.** A draft written through ChatGPT has not been seen on a real queue. The first night with staged work settles whether its writes land and how its default model writes a chapter. The Help Center page still says otherwise; if OpenAI makes that page true, this entry is superseded again.
