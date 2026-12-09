---
title: "Actions run once a change, the platform matrix runs on demand, and nothing deploys from them"
date: 2026-10-02
status: accepted
owner: Ari
---

# Actions run once a change, the platform matrix runs on demand, and nothing deploys from them

Supersedes the "on every push" of the Verification section of [Coast runs natively on Windows](2026-09-07-coast-runs-natively-on-windows.md). Corrects two statements of [Each session works on a branch and lands by pull request](2026-10-02-each-session-works-on-a-branch-and-lands-by-pull-request.md): that hosted Actions never start, and that the 2026-09-17 deploy workflow "stays off".

**Context.** GitHub wrote on 2026-10-02 17:59 UTC that the account had used all 2,000 Actions minutes the plan includes for October, two days into the month. The block of 2026-09-18 was that month's quota and not a dead account: it reset on 2026-10-01 and jobs ran again. Three things spent it.

- `tests.yml` ran a macOS job and a Windows job on every push. On a private repository a macOS minute bills as ten and a Windows minute as two, each job rounded up to a minute, so a run of under two minutes cost about fourteen. At least 118 runs since 2026-10-01: about three quarters of the quota, by count (the billing report needs a token scope the agent does not hold). The matrix tests the local build, retired on 2026-10-01.
- `tests.yml`, `server-tests.yml` and `audit.yml` ran on `push` and on `pull_request`, so a push to a pull request's branch ran each twice.
- `deploy.yml` was never off. It ran `fly deploy` after every green `server-tests` on master, about fifty times on 2026-10-01, beside the deploys made by hand.

**Decision.** Ari, 2026-10-02 ("go").

- **The platform matrix runs on demand.** `tests.yml` is `workflow_dispatch` only. It stays in the repo because `coast_server` imports `src/coast/`, and a change to the platform seam can still be checked from the Actions tab.
- **A change runs once.** `server-tests.yml` and `audit.yml` run on a pull request and on a push to master, not on a push to any other branch. The audit keeps its Monday run. `security.yml` already ran on pull requests only.
- **Nothing deploys from Actions by itself.** `deploy.yml` is `workflow_dispatch` only. The deploy is the one the pull-request decision names: by hand, from a detached `origin/master` worktree, after the full suite is green on the merged commit.

**Cost.**

- A Windows or macOS break in `src/coast/` is no longer found on the push that makes it. Nobody is onboarded onto a clone any more, so nobody meets it.
- A branch pushed without a pull request runs nothing.
- About five billed minutes a change instead of about nineteen, twice. The quota is still finite: some four hundred changes a month, and the checks stop when it is spent, as they have until 2026-11-01.

**Out.** Paying for minutes (Ari declined, 2026-09-25). The two failures the runs showed on master, a wall-clock assertion in `tests/server/test_careers_boards.py` and `oauthlib 3.3.1` under PYSEC-2026-4114, are their own changes. `security.yml` calls the Claude API on a metered key for every pull request; whether it should is not settled here.
