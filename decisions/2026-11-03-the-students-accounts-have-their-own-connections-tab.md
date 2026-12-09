---
title: The student's accounts have their own Connections tab
date: 2026-11-03
status: accepted
owner: Ari
---

# The student's accounts have their own Connections tab

## Context

A student could not find where to connect Gmail, Google Drive, Happenstance and the rest: the Google line sat under
Settings › AI & connectors, behind the agent, goal and shortcut fields, and Careers' accounts lived on a Careers tab
only an admin reaches in a browser. Ari asked for one page where a student connects Gmail, Drive, their LLM,
Happenstance and LinkedIn, and then for it to be easy to reach.

## Decision

1. **One tab, Connections**, in the rail under Upload, and in the phone's menu above Earn (the bottom bar holds five
   icons). `/connections` opens it. Settings › AI & connectors keeps a one-line pointer to it.
2. **One list of rows** (`coast_server/accounts.py`) drawn by both the Connections tab and Careers › Connectors, so
   the two cannot say different things about one account: Coast itself, Gmail, Google Calendar, Google Drive, and for
   a student Careers is open to, Happenstance, Apollo, Cosign and LinkedIn.
3. **Each row says only what the agent last reported** (report_apps or careers_accounts), with the app and the day,
   and a button to connect it in Claude (Plugins in ChatGPT). Coast still holds no key to any of them and does not run
   its own Google sign-in (decisions 2026-09-12, 2026-09-13, 2026-10-01: Gmail read is a restricted scope, with a
   yearly paid audit). Gmail takes the later of the two reports; report_apps counts only for the app in use
   (Codex, 2026-10-10).
4. **The Coast row** is the one Coast can see: a live connector grant. Its Disconnect is the existing
   `/connector/revoke`, and is not drawn in the page in Claude, where it would end the page it is pressed on.
5. **LinkedIn** stays the student's own export, and gains an optional profile link (`preferences.linkedin_url`,
   migration 0167), stored only as `https://www.linkedin.com/in/<name>`. careers_whoami hands it to the agent for the
   foot of messages, with the rule never to open it. There is no LinkedIn login field: the agent does not open
   LinkedIn (decision 2026-10-01), LinkedIn's terms forbid automated sign-in, and a store of students' passwords is a
   liability Coast will not hold.
6. **The lines that name a missing account link to the tab**: Today's missing-app line, the Inbox's Connect Gmail
   line, and Settings › AI & connectors. The tab carries a badge of what the agent said it cannot use, plus Coast
   when no agent is connected; nothing reported yet is not counted as missing.

## Costs

The dashboard's query count is unchanged: the export's count rides on the preferences read. One more tab in the
rail. Coast for Mac shows the tab through its web view; a native pane is not built.
