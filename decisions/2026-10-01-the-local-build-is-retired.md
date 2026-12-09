---
title: "The local build is retired; Coast is the hosted product"
date: 2026-10-01
status: accepted
owner: Ari
---

# The local build is retired

Ari, 2026-10-01: "nobody uses it anymore", then "update CLAUDE.md and
ONBOARD.md, the local build is retired".

Supersedes the "it stays that way for the trial cohort" clause of locked
decision 2 in `CLAUDE.md`, [Per-user data is untracked, and onboarding is a
Claude Code session](2026-09-03-per-user-data-is-untracked-and-onboarding-is-a-session.md),
and [One shared OAuth client ships in the zip](2026-09-05-one-shared-oauth-client-ships-in-the-zip.md).
It ends what [Personal tool before product](2026-08-27-personal-tool-before-product.md)
began; [Coast is hosted](2026-09-07-coast-is-hosted-and-the-student-keeps-only-the-connector.md)
stands and is now the whole product.

**Context.** The local build was one student per clone: a zip, a coding-agent
session that followed `ONBOARD.md`, launchd jobs, a dashboard file under
`data/cache/`. The trial cohort moved to the hosted product, and so did Ari.
On 2026-10-01 its Google client (`canvas-agent desktop`) was deleted, Ari's
six launchd jobs were retired and his `canvas-homework-draft` scheduled task
was disabled; the facts are in the notes at the end of
[The hosted app asks Google for no restricted scope](2026-10-01-the-hosted-app-asks-google-for-no-restricted-scope.md).

**Decision.** Coast is the hosted product at `coast-school.fly.dev`. Nobody
is onboarded onto a clone any more, and no new work goes into the local
build's scripts.

**What "retired" means in the tree.**

- `src/coast/` **stays.** It is the library `coast_server` imports
  (`coast.deadlines`, `coast.extract`, `coast.dashboard`,
  `coast.calendar_sync`, `coast.drive`, `coast.canvas_client` and others),
  and its tests stay in the suite. Do not delete or "tidy" it as dead code.
- `grading.py` and the conventions around it are unchanged.
- `scripts/` for the local pipeline (calendar fill, the daily job,
  `install_schedule.py`, `connect_google.py`, `package.sh`), `SETUP.md` and
  the zip flow are left in place and no longer work against Google: the
  client in `credentials.json` is deleted, so `token.json`,
  `token-drive.json` and `token-school.json` in a clone are dead.
- `ONBOARD.md` is a stub that says so. Its last full text is
  `git show 4cf16d0:ONBOARD.md`.
- `data/` in Ari's checkout is his own semester as the local build left it.
  Tests and render scripts still read it; nothing refreshes it.
- SQLite was the local build's store. The hosted product runs on Postgres,
  with the `users`/`students` tables the local build was never to have.

**Not done here.** `README.md`, `SETUP.md`, `docs/onboarding.md`,
`tasks/launch-todo.md` and `scripts/package.sh` still describe or serve the
local build. Deleting the local scripts is a separate decision.

**To undo.** Google keeps the deleted client restorable until about
2026-10-31; the launchd plists are in `~/Library/LaunchAgents` as
`.plist.retired`; the scheduled task is disabled, not deleted.

**Later the same day.** `README.md` and `SETUP.md` were updated on Ari's
word, so the "Not done here" list above is shorter by those two. `SETUP.md`
is a stub like `ONBOARD.md` (its last full text is
`git show 183681c:SETUP.md`), and `README.md` describes the hosted product,
with one section on the retired local build.

**And the rest of that list.** `docs/onboarding.md` is a stub that keeps
only its section 4, the trial protocol, which
`docs/onboarding-in-ninety-seconds.md` still uses. `scripts/package.sh`
refuses to run and says why (its last working text is
`git show 048e793:scripts/package.sh`); `package_inspect.py` and its tests
are untouched. `tasks/launch-todo.md` carries a dated note at the top saying
which items are history and which still apply. Nothing in "Not done here"
is left.
