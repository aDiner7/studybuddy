---
title: Coast runs natively on Windows; the platform seam is one module
date: 2026-09-07
status: accepted
owner: Ari
---

## Decision

Coast runs on a Windows PC as well as a Mac, natively: Python from
python.org, a `.venv`, and Task Scheduler where a Mac has launchd. Not
"install WSL": a student who buys a $10 month will not install a Linux
subsystem to use it.

Everything that differs between the two lives in `src/coast/platform.py`:
where the venv's interpreter is, how a tool is found when the scheduler
hands a job a bare PATH, what the install hint for a missing tool says,
how a notification is raised (osascript, or a WinRT toast from PowerShell),
how a file is opened, whether a pid is alive, and a directory lock to
replace `fcntl.flock`, which Windows does not have. No other module asks
`sys.platform`.

The scheduled entry points are Python, so the same file runs under either
scheduler: `scripts/sweep.py` is the sweep that was
`run-calendar-fill.sh`, `brief_tick.py` and `recording_tick.py` the two
tick jobs, and `scripts/install_schedule.py` writes the launchd plists or
registers the `schtasks` tasks. The onboarding scripts (`bootstrap`,
`set_canvas_token`, `connect_google`) are Python for the same reason. Every
`.sh` keeps its name as a one-line wrapper, so nothing already installed on
a Mac changes.

## Not ported

The iCloud folder watchers (phone decision, recordings inbox) are a Mac
feature; on Windows the Drive inbox poll covers recordings. GBrain,
`mcp-server.sh`, `sync.sh` and `package.sh` are author-only and stay Mac.
Tectonic is not on winget; the hint is the release download.

## Verification

The author has no Windows machine. `tests/test_platform.py` pins each
Windows branch by the command it would run, and
`.github/workflows/tests.yml` runs those tests on `windows-latest` and
`macos-latest`. "Works on Windows" is claimed only once that matrix is
green and a Windows student has run onboarding; the expected first-run
friction is Google OAuth's local redirect, the toast, and Task Scheduler
finding the venv interpreter.
