---
title: The live-render tests are deleted, and the post-merge gate is the whole suite
date: 2026-10-10
status: accepted
owner: Ari
---

# The live-render tests are deleted, and the post-merge gate is the whole suite

Supersedes [The post-merge gate leaves out the live-render file, and a run counts for its tree](2026-10-02-the-post-merge-gate-leaves-out-the-live-render-file.md) where it names that file: its gate, its full-suite triggers and its daily run. That a green run counts for its tree stands.

**Context.** `tests/test_live_render.py` drew the retired local build's page (decision 2026-10-01, the local build is retired) from Ari's live semester in `data/`. On 2026-10-10 a full run on master (b497bf8) failed 25 of its tests and none elsewhere: 3085 passed. The file tested a page no student is shown, on data that changes daily.

**Decision.** Ari, 2026-10-10: delete the file. After a merge the whole suite runs, `pytest -q`, in its own linked checkout as before; there is no separate gate and no daily full run. `tests/pagebuild.py` and `tools/jsrunner/` stay: `tests/conftest.py`, `tests/test_dashboard.py`, `tests/test_pagebuild.py` and `tests/server/test_motion_js.py` still use them.

**Cost.** The local build's rendered page loses its end-to-end checks; `src/coast/` keeps its unit tests.
