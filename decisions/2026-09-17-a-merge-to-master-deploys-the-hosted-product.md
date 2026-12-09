---
title: A merge to master deploys the hosted product
date: 2026-09-17
status: accepted
owner: Ari
---

Ari, 2026-09-17, after two merges this session that could not be deployed
from the session that made them: a GitHub Actions workflow deploys the
hosted product to Fly.io whenever the server tests pass on master, and on
demand from the Actions tab.

**What it does.** `fly deploy --app coast-school --remote-only` on the
commit the tests passed on, then a health check against the fly.dev
name. The release command in `fly.toml` runs the migration as it always
has. Nothing else: the app, its Postgres cluster and every secret are
still created and set by `scripts/hosted_deploy.sh` from Ari's machine,
which stays the first-deploy and secrets tool.

**What it needs.** One repository secret, `FLY_API_TOKEN`, a deploy
token scoped to the app (`fly tokens create deploy --app coast-school`).
The workflow fails with that instruction until the secret exists, rather
than silently skipping, so a merge that did not ship is visible.

**Why the tests gate it.** The workflow runs on the server-tests
workflow's completion, not on the push itself, so a red master never
deploys. The platform matrix is not a gate: it tests the local build.

**Cost.** Deploys now happen without a person watching the output, so
the 07:00 alert and the health check are the eyes; and a deploy token
lives in GitHub, scoped to one app and revocable from Fly.
