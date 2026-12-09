---
title: One shared brain server, and every session connects to it
date: 2026-09-30
status: accepted
owner: Ari
---

# One shared brain server, and every session connects to it

Supersedes how the brain is reached in [canvas-agent gets its own GBrain](2026-08-31-canvas-agent-gets-its-own-brain.md). What the brain holds, its home, and the three-brains rule are unchanged.

**Context.** Each Claude Code session started its own `gbrain serve` over stdio through `scripts/mcp-server.sh`. The brain is PGLite, an in-process Postgres with one owner per data directory. The first session took the lock and every later one was refused, so on an evening with several sessions open only one of them had brain search. The 2026-08-31 decision also says the server is declared in this repo's `.mcp.json`. No such file exists: the entry has always been in Ari's private `~/.claude.json` under this project.

**Decision.**

- One server. A launchd agent, `com.studybuddy.coast-brain`, runs `gbrain serve --http --bind 127.0.0.1 --port 3141 --surface verbs` with `GBRAIN_HOME=~/.gbrain-canvas` and this repo as its working directory. RunAtLoad, KeepAlive, ThrottleInterval 60. Logs at `~/.gbrain-canvas/serve.log` and `serve.err`. The plist is a machine file and is not tracked.
- Loopback only, passed explicitly, on an explicit port so no other brain can collide with it on gbrain's default.
- One bearer token, `coast-claude`, scopes `read,write`, never `admin`. It lives as a header on the `canvas-gbrain` entry (`"type": "http"`) in `~/.claude.json`. It is not in the repo, `.env`, or the brain.
- `scripts/mcp-server.sh` is deleted. `scripts/brain-status.sh` replaces its one job: say loudly that the brain is down and how to bring it back.
- `scripts/sync.sh` stops the server, runs its three commands with every exclude unchanged, and starts the server again on any exit. Sessions have no brain for the length of a sync.
- Codex has no brain entry and this does not add one.

**Rejected.**

- Real Postgres. It handles many connections natively, at the price of a database service to keep running and a migration, for an index that can be rebuilt from Markdown at any time.
- Serve-delegated sync with `gbrain sweep --once`, which would have avoided the stop. It refuses `--repo` and `--exclude` by design. Moving the excludes into gbrain's persisted `sync.exclude` setting would make it work, and would take the inbox review gate and the credential guard out of a tracked script and put them in a database setting nobody reviews.

**Evidence.** A trial on a throwaway brain: 401 without the token, Claude Code connected with the static header and no OAuth flow, four simultaneous `recall` calls answered correctly, and delegated sync refused `--repo`. On the real brain: `claude mcp list` shows `canvas-gbrain` connected over HTTP; `scripts/sync.sh` exited 0 and brought the server back; a `recall` for a decision written the same day returned it and a query naming an inbox plan did not return the plan; `launchctl kickstart -k` had `/health` answering again in about a second; `brain-status.sh` exits 69 with the label when the agent is unloaded.

**Not tested.** Two desktop sessions searching side by side, and a session that was already open while the server restarted.

**Consequences.**

- Any direct `gbrain` command against this home fails while the server runs, apart from `sync` without flags and `sweep`, which pass through it. Stop the agent first, or use `scripts/sync.sh`.
- A wedged server now blocks every session, where before it blocked one. gbrain has an opt-in stall watchdog (`GBRAIN_SERVE_STALL_WATCHDOG_MS`); it is not enabled.
- A session opened in a worktree has a different project path and does not inherit the `~/.claude.json` entry.
