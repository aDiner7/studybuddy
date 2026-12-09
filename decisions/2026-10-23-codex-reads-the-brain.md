---
title: Codex reads the brain with its own read-only token
date: 2026-10-23
status: accepted
owner: Ari
---

# Codex reads the brain with its own read-only token

Supersedes one point of [One shared brain server](2026-09-30-one-shared-brain-server.md): "Codex has no brain entry and this does not add one." Everything else in that decision holds, loopback-only binding included.

**Context.** Ari, 2026-10-23: the other agents he works with (Codex, Grok Bot, Muse, Boardy) should have the brain too. He approved a plan with steps per tool and took the recommended answers. This decision covers the step that stays on this Mac. Putting the brain online for Muse, Boardy, and Grok Bot if it calls from its cloud is a later step with a decision of its own, and it is not taken here.

The 2026-09-30 decision was also wrong on one point. Codex did have a brain entry: `.codex/config.toml` in this repo (Git-ignored) still started `scripts/mcp-server.sh` over stdio, and that script was deleted that day. The entry was dead, not absent.

**Decision.**

- A second token, `codex`, with scope `read` only. It cannot `remember` or `forget`: the server hides write verbs from it.
- The entry stays project-scoped. The `canvas-gbrain` entry in this repo's own `.codex/config.toml` now points at `http://127.0.0.1:3141/mcp` with `bearer_token_env_var = "CANVAS_GBRAIN_TOKEN"`. Codex started in another repo has no brain, which keeps the three brains apart.
- The token is in the macOS Keychain (item `canvas-gbrain-codex`). `~/.zshenv` exports it as `CANVAS_GBRAIN_TOKEN`, so every zsh, and every Codex launched from one, has it. It is not in the repo, `.env` or the brain.
- Revoke with `gbrain auth revoke codex`. The server must be stopped first, as for any direct `gbrain` command.

**Evidence.** In this repo, `codex mcp list` shows `canvas-gbrain` over HTTP with bearer-token auth. In `~/Projects/QuickBill` it shows no such entry. `codex exec` (ChatGPT login, not a metered key):

- `recall` for "one shared brain server" returned this decision's predecessor with its date;
- a recall naming an inbox plan returned no plan;
- no `remember` tool was offered.

A fresh `zsh -c` has the variable set.

**Not tested.** Codex started by `/codex:rescue` from a Claude session that predates `~/.zshenv`. Sessions opened after 2026-10-23 inherit it.
