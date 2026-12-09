---
title: Coast for Mac is deleted, and the screen tools with it
date: 2026-11-15
status: accepted
owner: Ari
---

# Coast for Mac is deleted, and the screen tools with it

## Context

`2026-11-04-today-in-claude-sits-on-glass-over-the-coast` shelved the Swift app with its code kept.
Since then Muse alone runs Coast (2026-11-11). The connector's four screen tools reach a screen only
through that app's socket, so with the app shelved they could not run for anyone without an old build.

## Decision

Ari, 2026-11-15, asked to delete the app and the screen tools. This supersedes
[2026-11-02 Coast gets a Mac companion beside the connector](2026-11-02-coast-gets-a-mac-companion-beside-the-connector.md),
[2026-11-02 the student's agent drives the Mac through the connector](2026-11-02-the-students-agent-drives-the-mac-through-the-connector.md),
[2026-11-02 Coast for Mac is a panel, a window and explain](2026-11-02-coast-for-mac-is-a-panel-a-window-and-explain.md),
[2026-11-02 the Mac app onboards like HeyClicky](2026-11-02-the-mac-app-onboards-like-heyclicky.md),
the two 2026-11-03 Mac decisions, and the "code stays in `apps/mac`" line of 2026-11-04.

Gone:

- `apps/mac`.
- `coast_server.companion`, `coast_server.mac_onboarding`, `coast_server.screen`; every `/companion/*`
  route and the `/companion/link` socket; the private relay on port 8001; `/finn/perch`.
- `screen_start`, `screen_look`, `screen_act` and `screen_end` from `tools/list`, the scope map, the
  connector page and the driver spec (Contract C).
- The Mac window's session (`auth.mac_session`, `oauth.sign_out_mac`, the `coast_mac` cookie) and
  `tools.get_panel`.

Stays, on purpose:

- **The tables** (`companion_use`, `companion_links`, `companion_runs`, `sessions.mac`), which account
  deletion still clears. Ari: nothing dropped.
- **`oauth.MAC_CLIENT_ID`, `oauth.AGENT_GRANT`** (moved from `companion`) **and the `/mcp` refusal**: no Mac
  grant can exist after migration 0174, so they filter nothing now; they stay as a second lock.

Ended, after Codex's two reviews the same day (a deleted route does not end a credential, and a check in the
app does not bind an old machine mid-deploy) and with Ari's yes: migration 0174 makes `session_student` answer
nobody for a Mac session, deletes the Mac sessions, codes and tokens, and deletes the `coast-mac` client's row.
Both tables that name a client hold a foreign key to it, so the database refuses any new Mac code or token,
from any version of the app and through refresh as well. It drops no table and no column.
- **The `screen` scope name** in `scopes.ALL`. Stored grants hold it, and a full grant is recognised by
  equality with that set; it gates no tool now.
- The `mac_opened` milestone and the `mac` pulse tab, which are values in stored rows.

## What it costs

Muse loses `screen_start` as a way into a homework tool; a brief's `enter` now names Claude in Chrome
and computer use only. An installed copy of the app can no longer sign in. The
Fly secrets `RELAY_SECRET` and `COMPANION_ENABLED` are unused and can be unset by hand.

`DRIVER_SPEC` stays 1 although Contract C left the spec: no driver could run a screen contract without the
app, so no deployed driver's writes change, and a call to a `screen_*` tool is now refused as an unknown tool.

## Not decided here

Removing the unused tables, and the now-unreachable Mac branches of `oauth.check_authorize` and `connect.py`.
