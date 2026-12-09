---
title: The brain syncs itself every night, from merged master
date: 2026-10-23
status: accepted
owner: Ari
---

# The brain syncs itself every night, from merged master

Adds to [One shared brain server](2026-09-30-one-shared-brain-server.md), which left the sync manual. What the brain indexes and the excludes in `scripts/sync.sh` are unchanged.

**Context.** On 2026-10-23 the brain was last synced on 2026-10-09, by hand. Its readers (every session, Codex since 2026-10-23, and Muse's auto-responder) were answering without two weeks of decisions. `sync.sh` also read the main checkout, which nobody pulls since sessions work in worktrees: it was 111 commits behind `origin/master`, so a sync would still have missed most of them.

**Decision.**

- `sync.sh` reads `COAST_BRAIN_REPO` when set, and the main checkout otherwise, so a sync by hand works as before.
- A launchd agent, `com.studybuddy.coast-brain-sync`, runs at 04:30. That's after the 02:00 Coast night and before the 06:30 Morning Board; launchd runs a missed slot on wake. It runs `~/agents/bin/coast-brain-nightly.sh`, a machine file outside the repo, which:
  1. takes a lock;
  2. moves the detached worktree `~/projects/coast-brain-src` to `origin/master`;
  3. checks that Ollama answers;
  4. runs that worktree's `sync.sh` with `COAST_BRAIN_REPO` pointing at it;
  5. checks the server is back.
- Only merged master reaches the brain. Merged is reviewed, which is the same gate as the inbox exclude.
- A failed night raises a macOS notification and a mail to this project's agent-loom mailbox. The log is `~/Library/Logs/coast-brain-sync.log`.
- Embeddings stay local (`ollama:nomic-embed-text`). The sync makes no metered call.

**Evidence.** A dry run against `origin/master` (238c026) was incremental from the last synced commit, d554f425: about 190 added pages and 7 modified, no full re-import.

**Consequences.** The brain is offline for a few minutes around 04:30. Muse's responder leaves mail queued while the brain is down.
