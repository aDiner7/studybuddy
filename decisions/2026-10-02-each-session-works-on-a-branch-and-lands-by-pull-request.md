---
title: Each session works on its own branch and lands by pull request
date: 2026-10-02
status: accepted
owner: Ari
---

# Each session works on its own branch and lands by pull request

Supersedes [A merge to master deploys the hosted product](2026-09-17-a-merge-to-master-deploys-the-hosted-product.md), which has been dead in practice since hosted Actions stopped starting on 2026-09-18.

**Context.** Coast is built by agents: several sessions at once, all in one working tree, all committing to master and pushing. Three accidents came from that shape, not from the code: a commit swept in another session's hunk, two files were emptied and restored from a stash commit (2026-09-29), and a rejected push was followed by a deploy of the local tree anyway (2026-09-30). The review gate (green suite, then Codex "safe to ship") is a rule the agent follows and nothing enforces; while Codex is out of quota until 2026-10-04, commits have gone live on an in-house audit with the Codex pass owed. Ari, 2026-10-02: the work is agentic, so the agent is the author and he is the second person; use pull requests.

**Decision.**

- **One session, one branch, one worktree.** A session that will change tracked files starts a branch from `origin/master` in its own worktree. No session edits the shared tree on master. Reading there is fine.
- **A change reaches master only through a pull request.** The session pushes its branch and opens the PR with `gh`. The PR's body carries what a reviewer needs: what changed, the result of the tests the change touches, and the Codex verdict or the words "Codex pass owed". The full suite is not run for a PR.
- **The full suite runs once, on master, after the merge.** Ari, 2026-10-02: run the full suite when a change has merged into master, not on the PR and not before the merge. It runs in the deploy checkout, a detached `origin/master` worktree, so the tree tested is the tree deployed. Its tail goes on the merged PR as a comment.
- **A red master does not deploy.** Nothing is deployed from a master whose suite has not gone green since its last merge. A red run is fixed by the next PR or undone by a PR that reverts the merge, whichever is quicker; no other PR merges until master is green again.
- **Who merges.** The agent merges when the tests the change touches are green and Codex has said safe to ship. Ari merges when the change is a design decision, or when the Codex pass is owed: such a PR waits open rather than landing on an in-house audit. Ari may merge it himself knowing that.
- **One merge at a time.** Merges land one after another, each rebased on the master before it, so a red suite points at one merge.
- **How it merges.** `gh pr merge --rebase --delete-branch`. History stays linear, as it is now. The merge happens on GitHub, so no session ever pushes to master from a local checkout.
- **What deploys.** Nothing deploys on a merge. The deploy is still `fly deploy` by hand from a detached `origin/master` worktree, after the merge is confirmed to have landed. The 2026-09-17 decision's workflow stays in the repo and stays off.
- **What does not need a PR.** Untracked files: `00-inbox/` drafts, `data/`, the memory directory. Everything tracked does, decision files included.

**What this does not give.** A lock. GitHub refuses branch protection on this repository (`403: Upgrade to GitHub Pro or make this repository public`, read 2026-10-02), and `gh` is signed in as Ari, so an agent that can open a PR can also merge it or push past it. Without protection the PR is isolation and a record, and the gate is still a rule.

**The lock is a `pre-push` hook.** Ari, 2026-10-02: the hook. `.git/hooks/pre-push` refuses any push whose target is `refs/heads/master` and says why; worktrees share the clone's hooks, so one file covers every session on this Mac. Its tracked copy is `scripts/hooks/pre-push`, installed by copying it into `.git/hooks/`. It is skipped by `--no-verify` and does not exist on another machine or in a cloud routine: it stops the accident, which is what has happened, not intent. GitHub Pro, which would make the rule real everywhere, was the other candidate and is not taken; making the repository public was never one.

**Cost.**

- Every session sets up a worktree before it can run the suite: `data/` linked (the tracked `data/` directory removed first, or the link nests) and the jsrunner's `node_modules` linked. The shared tree needed none of that.
- A step per change: push the branch, open the PR, merge it, fetch before deploying. Minutes, and they are the agent's except where Ari merges.
- Hosted Actions still never start, so a PR shows no checks. The suite's result on the PR is the agent's word, as it is today.
- Master can be red. A PR merges on its own tests, so what only the full suite finds, it finds after the merge, on master, and every session branching from master in that window branches from a broken tree. The saving is the 8 to 14 minutes a full run costs on every PR; the guard is that a red master never deploys.
- Two sessions that touch the same lines now meet at the merge as a rebase conflict instead of in the working tree. That is the intended trade: a conflict is visible, a swept hunk was not.
- The cloud routines that commit (`coast-sentry-fixer`) already work on branches; they would open PRs instead of leaving branches, a change to their prompts.

**Not decided here.** Whether work already on master with a Codex pass owed is reverted or left; this decision is about what lands next.
