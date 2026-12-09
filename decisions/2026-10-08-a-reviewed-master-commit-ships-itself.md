---
title: A reviewed master commit ships itself from Ari's Mac
date: 2026-10-08
status: accepted
owner: Ari
---

# A reviewed master commit ships itself from Ari's Mac

Supersedes the hand deploy in [Each session works on its own branch and lands by pull request](2026-10-02-each-session-works-on-a-branch-and-lands-by-pull-request.md) and [The post-merge suite runs in its own checkout](2026-10-02-the-post-merge-suite-runs-in-its-own-checkout.md): the post-merge run and the deploy after it are no longer typed by Ari or an agent. Merging by pull request, and the Codex pass a PR merges on, are unchanged.

**Context.** Hosted Actions have not run since GitHub billing stopped them, and CI moved to a collaborator's self-hosted `coast-ci` runners on 2026-10-08 (PRs 164 and 165), with deploy deliberately kept off them so `FLY_API_TOKEN` never reaches a shared machine. That left every deploy waiting on Ari typing `fly deploy`, because auto mode refuses the agent's.

**Decision.** `scripts/ship.py`, run by launchd every ten minutes (`install_schedule.py ship`), ships a new `origin/master` commit in four steps, each a gate:

1. A review of the diff since the last shipped commit by an agent that did not write it, before any of the change's code runs: `codex exec` in a read-only sandbox, or `claude -p` in plan mode on the Max plan with `ANTHROPIC_API_KEY` removed and project settings off, when Codex gives no verdict. Both run from an empty directory, so the change's `CLAUDE.md`, `AGENTS.md` and `.claude/` settings cannot configure them; the rules they read are the deployed commit's `CLAUDE.md`, and the prompt treats text in the diff that addresses the reviewer as a finding. It ships only on a last line of exactly `SAFE TO SHIP`, which the prompt reserves for a diff with no P0 or P1 finding; any Codex output saying NOT SAFE TO SHIP blocks, so a misformatted block never reaches Claude.
2. Local CI in `../coast-ship-ci`, a worktree of the commit, in a venv built from the commit's own `requirements-server.lock` (the image's dependencies), with `data/` linked and nothing from the environment but `PATH`, `HOME` and the locale: the suite, the server suite on its own Postgres 16 (no `initdb`, no run), pip-audit, ruff, bandit and gitleaks, the same checks as the `coast-ci` workflows.
3. `fly deploy --remote-only` from that worktree, after `data/` is the tracked files again and the tree is clean, ignored files included, and still at the commit.
4. A live check: `/health` answers 200 and `/mcp` answers 401 with its OAuth `resource_metadata` challenge. A failed or timed-out deploy, or a failed check, deploys the previous release's image from the previous commit's checkout (its `fly.toml`), and the rollback is checked in turn. The connector reads its tool list from the live server, so this deploy is also the MCP update.

A commit that fails review, CI, the deploy or the live check is recorded in `~/.config/coast/ship/failed` and never retried; the fix is a new commit. A problem that is the machine's, not the commit's (a checkout that fails, no Postgres, a venv that will not build, no verdict from either reviewer, no release to roll back to) is retried at most hourly with one alert, and a review or CI that passed is not run again. There is no deploy without a release to roll back to. Every outcome goes to the ntfy alert topic, which carries only a short hash, a log name and an image reference.

launchd runs a copy of `ship.py` taken from `origin/master` when it is installed, not the working checkout other sessions edit. One run at a time, by an `flock` the kernel releases when its process ends. The state directory and logs are owner-only.

The pipeline went through a Codex pass (eight findings, PR 171) and, when Codex stopped three times without a verdict, a fresh Claude reviewer (one P1, five P2s); this text is the design after both.

**Consequences.** A rollback restores code, not the database: a migration that ran stays, and the alert says so when a shipped diff contains one. Nothing ships while the Mac sleeps; the next run catches up. CI runs on the live `data/` and the image carries the tracked `data/`, as under the post-merge decision; only `data/yu-no-class-days.json` reaches the image. A reviewer can still be argued with by a change it reads, and the change's tests run as Ari, with his real `HOME`, after the review: a throwaway `HOME` was tried and dropped, because the diagram and resume tests need the Chromium and LaTeX caches under the real one and it hid only the usual paths anyway. The guard is that the change already merged through a pull request and its review. The deploy Mac holds the Fly credentials, as it did when Ari deployed by hand. `ship.py --dry-run` runs CI and review without deploying; `--init` marks the current master as shipped.
