---
title: "The project is named Coast"
date: 2026-09-02
status: accepted
owner: Ari
---


`canvas-agent` was a description of the plumbing, not the product. The name is
now **Coast**: it describes the semester the tool is supposed to produce, and it
reads as a verb at the command line. Positioning drops the "what to skip"
framing — same output, stated as pricing rather than as permission to slack:

- Repo description: *A Canvas agent that turns your coursework into a plan.*
- Tagline: *Spend your time where the grade is.*

"Canvas" stays out of the product name deliberately. It is Instructure's
trademark; describing Coast as *for* Canvas is nominative use and fine, putting
Canvas *in* the mark is not.

**Renamed:** the Python package `src/canvas_agent/` -> `src/coast/` and all 269
import sites, the `pyproject.toml` project name, and prose in `README.md`,
`RESOLVER.md`, and `CLAUDE.md`.

**Deliberately NOT renamed — three classes of load-bearing string:**

1. **Live Google Calendar identity keys.** The `canvas_agent_uid` /
   `canvas_agent_id` extendedProperties keys and every `canvas-agent-*` uid
   prefix (`canvas-agent-{course}-block`, `canvas-agent-due-`,
   `canvas-agent-study-`) are written into 293 live calendar events. Renaming
   them orphans every one: `prune_orphans` stops matching and a re-run
   duplicates the calendar instead of updating it in place. A blanket
   `canvas_agent` -> `coast` substitution would have hit `canvas_agent_uid`,
   which is exactly the bug this entry exists to prevent. The rewrite used a
   negative lookahead on `_uid` / `_id` for that reason.
2. **launchd labels.** `com.studybuddy.canvas-agent{,-brief,-evening,-midday,
   -recording}` are installed and running. Changing a label does not rename the
   installed agent, it creates a second one -- the old plist keeps firing and
   the job runs twice a day.
3. **The repo directory.** ~~Still `~/projects/canvas-agent`~~ — **superseded
   the same day; see [The repo moved to ~/projects/coast](2026-09-02-the-repo-moved-to-projects-coast.md).** It was left in place here because it is
   referenced by absolute path from `.mcp.json`, `scripts/mcp-server.sh`,
   `sync.sh`, `run-recording-watch.sh`, and the installed plists, so moving it
   was a separate change with its own reinstall step. That change has since
   been made: the repo now lives at `~/projects/coast`.

Historical records (this file's earlier entries, `decisions/`, `tasks/`,
`docs/codex-review-response.md` prose) keep the old name, per append-never-
rewrite. Only the `src/canvas_agent/` -> `src/coast/` path segment inside
codex-review-response.md links was updated, so the links still resolve.

**Verified:** 736 passed / 2 skipped, identical to the pre-rename baseline; all
33 modules import; `audit_calendar.py` against the live calendar reports
MISSING 0, EXTRA 0, which confirms uid matching survived.
