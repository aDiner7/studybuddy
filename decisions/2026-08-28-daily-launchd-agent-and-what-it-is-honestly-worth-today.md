---
title: "Daily launchd agent, and what it is honestly worth today"
date: 2026-08-28
status: accepted
owner: Ari
---


**Installed:** `com.studybuddy.canvas-agent`, daily at 07:00, running
`scripts/run-calendar-fill.sh` → `calendar_fill.py --google`. Verified by
triggering it through `launchctl start` (not just the shell): exit 0, empty
stderr, 0 inserted / 28 updated.

**Why launchd and not a scheduled cloud agent:** the job needs local secrets
(`.env`, `credentials.json`, `token.json`) and a local checkout with no git
remote. A cloud sandbox has none of those.

**Unattended auth works** because the token carries a `refresh_token`
(`access_type=offline`); the client refreshes without a browser. If the grant is
ever revoked, the run fails and says so in the log rather than hanging.

**Two bugs found only by actually running it:**

1. `status=$?` in the wrapper — **`status` is read-only in zsh**, so every run
   exited 1 despite succeeding. Renamed `rc`.
2. `calendar_fill.py` reported MAT-1160's skip reason as `unknown`; it now says
   `term ended 2026-01-01 -- finished course`.

**No absolute user paths in tracked source.** The wrapper derives the repo from
its own location (`${0:A:h:h}`), and the plist — which launchd requires to be
absolute — is *generated* by `scripts/install-launchd.sh` rather than committed.
`--remove` unloads and deletes it.

**Stated plainly: this job does almost nothing today.** `calendar_fill.py` reads
`data/extracts/` and writes Google. It does not touch Canvas. So the daily run
rewrites the same 28 events forever. It earns its keep only when either:

- a **deadline sweep** exists (Canvas → calendar), which is not built; or
- new extracts appear — and extraction is in-session by decision, so that is a
  conversation, not a cron tick.

Installing it now is defensible as plumbing-proven-early, not as value delivered.
The honest next step for automation is a Canvas *watch*: detect new courses in
the current term, syllabi that became readable, and assignments appearing — all
of which currently require a human to notice.
