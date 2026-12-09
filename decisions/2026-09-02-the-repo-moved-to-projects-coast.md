---
title: "The repo moved to ~/projects/coast"
date: 2026-09-02
status: accepted
owner: Ari
---


Supersedes item 3 of [The project is named Coast](2026-09-02-the-project-is-named-coast.md), which said the directory was staying at
`~/projects/canvas-agent`. It has moved to `~/projects/coast`.

**The move itself is trivial; the references are not.** Four surfaces hold the
path absolutely, and three of them live outside the repo where no test would
have caught a miss:

1. **Tracked repo files** — `.mcp.json`, `CLAUDE.md`, `scripts/mcp-server.sh`,
   `scripts/sync.sh`, `scripts/run-recording-watch.sh`, and the file links in
   `docs/codex-review-response.md`.
2. **The five installed launchd plists** in `~/Library/LaunchAgents`. These are
   the dangerous ones: a plist pointing at a missing script fails silently at
   its scheduled hour, so the morning calendar fill would simply stop happening
   with no error anyone would see until the calendar drifted.
3. **The venv.** A Python venv is not relocatable. 17 files in `.venv/bin`
   embed the absolute interpreter path in their shebang — `pytest`, `pip`,
   `dotenv` and the rest — plus `activate`, `activate.csh`, `activate.fish`,
   and `pyvenv.cfg`. `.venv/bin/python` itself is a symlink to the Homebrew
   3.12 outside the repo, so `python -m pytest` kept working and would have
   masked the breakage; `.venv/bin/pytest` was what actually broke. Rewriting
   the shebangs fixed it without recreating the venv, which would have
   re-resolved every dependency version for no reason.
4. **Nothing in `.venv/lib`** — checked, no `.pth` or dist-info held the path.

**Order matters.** The launchd jobs were booted out *before* the move and
bootstrapped again *after* the plists were rewritten, so no job could fire
against a half-moved tree.

**Labels unchanged.** The jobs are still `com.studybuddy.canvas-agent*`. Only
their paths changed. Renaming a label is still the separate, riskier change
described in [The project is named Coast](2026-09-02-the-project-is-named-coast.md) — launchd would treat a new label as a new job
rather than a rename.

**Verified from the new path:** 736 passed / 2 skipped, unchanged; all 33
modules import; `.venv/bin/pytest` and `.venv/bin/pip` both run; all five
launchd jobs bootstrap with status 0 and their target scripts exist and are
executable; `audit_calendar.py` against the live calendar reports 293 sessions,
MISSING 0, EXTRA 0, DUPLICATE 0 — so Google auth and uid matching both survived.
