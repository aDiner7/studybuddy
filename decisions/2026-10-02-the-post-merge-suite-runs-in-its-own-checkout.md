---
title: The post-merge suite runs in its own checkout, not the deploy checkout
date: 2026-10-02
status: accepted
owner: Ari
---

# The post-merge suite runs in its own checkout, not the deploy checkout

Supersedes one sentence of [Each session works on its own branch and lands by pull request](2026-10-02-each-session-works-on-a-branch-and-lands-by-pull-request.md): "It runs in the deploy checkout, a detached `origin/master` worktree, so the tree tested is the tree deployed." The rest of that decision stands.

**Context.** That sentence was written before the first merge under it, and the first merge (PR 8, `ed15386`) showed it cannot be followed. The suite reads Ari's live semester from `data/`, so a checkout that runs it has its tracked `data/` directory removed and a link to the live one put in its place, with the venv and the jsrunner's `node_modules` linked beside it. The image is built from the deploy checkout and copies `data/yu-no-class-days.json` out of it (`Dockerfile`, with `.dockerignore` allowing only that file, `src/` and the requirements). A deploy checkout whose `data/` is a link is no longer the commit: the build takes that file from Ari's working data or fails to find it, and neither is the tree that was tested.

**Decision.**

- **The suite runs in a checkout of its own.** A detached worktree of the merged commit, with `data/`, the venv and `node_modules` linked, removed when the run is over. The deploy checkout is never linked to anything and is never where tests run.
- **The same commit, not the same directory.** "The tree tested is the tree deployed" means the commit: the suite's result is recorded against the commit's hash on the merged PR, and the deploy checkout is at that hash when `fly deploy` runs. A deploy from a hash with no green run recorded does not happen.

**Measured.** The first run under this, on `ed15386` after PR 8, in a linked checkout: 2462 passed, 5 skipped, none failed, 569 s. The three local-build tests that failed in a linked checkout on 2026-09-15 pass in one now, so no failure is excused: any failure is a red master.

**Cost.** A second worktree is made and removed per merge, about a minute beside a run of nine and a half.
