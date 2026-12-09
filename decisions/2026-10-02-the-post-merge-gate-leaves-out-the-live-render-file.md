---
title: The post-merge gate leaves out the live-render file, and a run counts for its tree
date: 2026-10-02
status: accepted
owner: Ari
---

# The post-merge gate leaves out the live-render file, and a run counts for its tree

Supersedes one bullet of [Each session works on its own branch and lands by pull request](2026-10-02-each-session-works-on-a-branch-and-lands-by-pull-request.md): "The full suite runs once, on master, after the merge." Every other bullet of that decision stands, "One merge at a time" and "A red master does not deploy" included. [The post-merge suite runs in its own checkout](2026-10-02-the-post-merge-suite-runs-in-its-own-checkout.md) stands whole. Ari, 2026-10-02: approve.

**Context.** The rule's first day, read from the merged PRs and the run logs:

- 14 merges (PRs 8 to 16 and 18 to 22). 7 full runs are recorded on them, 548 to 592 s each, about 66 minutes of suite. One suite runs on the Mac at a time, so two sessions waited on each other.
- The rule was not kept as written. PR 13's run covered 11 and 12, PR 18's comment says "this and #16 together", and PRs 15, 20, 21 and 22 have no run recorded on them (a run may have happened; the record is what is missing). `22e8f16` (PR 22) is recorded in the session notes as live, Fly v371. The second decision says "A deploy from a hash with no green run recorded does not happen."
- About 70% of a run is one file. `tests/test_live_render.py` is 74 of about 2,480 tests. A run on 2026-09-29 in which that file skipped (jsdom not linked) took 154 s for 2,073 tests; full runs that week took 520 to 540 s. So the file is roughly 400 s and the rest roughly 2.5 to 3 minutes. These are from logs, not a fresh timing; `pytest -q --durations=40` on master gives the exact split and has not been run, because other sessions' suites held the machine both times it was checked.
- That file tests the retired local build. It builds `scripts/build_dashboard.py` from `src/coast/`, fetches live from Canvas with Ari's token, reads his `data/`, and runs the page in node. Nothing it runs imports `coast_server`. Of the 67 files the day's merges changed, none is under `src/coast/`, `scripts/build_dashboard.py`, `tools/` or the page-build tests; 27 are under `src/coast_server/`.
- It is a poor gate wherever it runs: its result depends on live Canvas, the minute of the build and what Ari's semester holds that day (two of its tests skip when "the live data had nothing to bake").
- The suite is reported to have passed on `916504c` (PR 20 has no run recorded, so nothing on the PR shows it) and the deploy failed (v369): `main.py` passed `Deps` a keyword it no longer took, and no test imports `main.py`. `03a2e8f` added a test that reads `main.py`'s `Deps(...)` call; it still is not imported.

**Decision.**

- **The post-merge gate is the suite without `tests/test_live_render.py`.** `pytest -q --ignore=tests/test_live_render.py`, in its own linked checkout as now, its tail on the merged PR as now. It keeps every server test and every `src/coast/` unit test, which is where the 40-odd `from coast...` imports in `coast_server` are covered.
- **The live-render file runs when it can change, and once a day.** A merge that touches `src/coast/`, `scripts/`, `tools/jsrunner/`, `tests/pagebuild.py` or `tests/test_live_render.py` runs the full suite instead of the gate. Otherwise the first post-merge run of each day is the full suite. A red live-render test in a full run that a touching merge caused is a red master like any other. In the daily run it is not: it gets a fix PR that day and does not hold the deploy, because that file fails on live Canvas and the day's data as readily as on the code.
- **A run counts for its tree, not its commit.** A green run is recorded with `git rev-parse <commit>^{tree}` and with which run it was, gate or full. A gate record never stands in for a full run that is owed. A merged commit whose tree hash equals one already recorded green needs no second run; the PR comment says which run covers it. This is what was done for S1. It lets a session run the gate on its branch, rebased on current master, before merging; if master moved in between, the trees differ and the run is owed, so the rule checks itself.
- **Every merge gets a line.** Either a run's tail or "covered by the run on tree `<hash>`". A merged PR with neither is a master that has not gone green, and does not deploy.
- **The entry point is imported by a test.** `tests/server` imports `coast_server.main` with a throwaway environment and asserts `app` exists. Built as its own PR; not built by this one.

**Options weighed.**

1. *Skip on an equal tree.* Adopted, above. Sound, and free. Alone it saves nothing: it only pays when a branch run already happened.
2. *Batch merges.* Not adopted. It keeps the nine-minute run and the queue and gives up "a red suite points at one merge". It is what happened on the first day without being decided, and the record went missing with it.
3. *Full run on the branch before the merge.* Not adopted as the rule. It contradicts "not on the PR and not before the merge", and with several sessions it races: two branches green on the same master, the first merge makes the second's run stale. The tree rule gives its benefit to a session that wants it without requiring it.

**Cost.**

- A merge that breaks the local dashboard through a path not on the list is found up to a day late instead of in ten minutes. The local build is retired; the page it breaks is one nobody is served.
- The path list is a rule the agent follows, like the rest. Nothing enforces it.
- The 2.5 to 3 minute figure is an estimate from one skipped-file run on 2026-09-29. If the real gate is slower, `tests/test_dashboard.py` (8 live page builds) is the next file to look at.
- The import test needs `main.py`'s environment faked; if `ServerSettings.from_env()` or the engines reach for something real at import, the test costs more than a few lines.

**Not decided here.** Whether the live-render file should be made hermetic or deleted with the local build; whether the four merges with no recorded run are run now or left to the next full run.
