---
title: The dashboard takes the sky-blue blend
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

The hosted dashboard is restyled after Claude and Codex, keeping Coast's
ground, sky blue and red. Ari picked "Blend · sky blue" from three mocks
(https://claude.ai/artifact/4NSwg3dX9UUqAebaVEWzch) and approved the plan
in `00-inbox/2026-09-29-sky-blue-blend-plan.md`.

- **A text sidebar.** From 1100px wide (and taller than a phone held sideways) the rail is 232px; from 900px to 1099px it stays the 80px icon rail so the other tabs keep their width: Coast in the serif,
  the sections as rows with the icon beside the name, the ask button, then
  "Classes" with one row per course that opens Notes on that course's
  filter, and Feedback and Settings at the foot. The current section sits
  on the `--wash` fill with an 8px radius instead of the accent edge. The
  phone keeps its bottom bar, without the classes.
- **The serif for display lines.** Section headings and the next class's
  name join the masthead and the tab titles in `ui-serif` at weight 500.
  This is the system serif, not a web font (Ari, 2026-09-29).
- **Today in one column** of at most 860px: Needs you, then Runs, then
  School mail. The other tabs keep their widths and their class rail.
- **Runs replaces Written overnight.** It has one row per item, with its
  state in words:
  - running (`claimed`);
  - needs you, with the reason;
  - done, with the time it was written in the last day;
  - waiting (`queued`).

  Eight rows at most, and at most two needs-you rows (the rest counted in
  the heading), because parked items only accumulate. A claim past its
  `claimed_until` shows as waiting, not running: its agent stopped. Coast
  records no progress within an item, so there is no progress bar. It replaces 2026-09-13's one row per course.
- **The band** loses its 4px edge and takes a 14px radius on a 10% wash.

## Exceptions to DESIGN.md this makes

- Monospace for a run's state and time only.
- A radius on the band.
- A wash on the current sidebar row.

## Not changed

- The local build (`scripts/build_dashboard.py`) keeps the old skin until
  a follow-up.
- No data, query or migration changed; the SQL counts in `test_perf.py`
  stand.

## Supersedes

- The rail entry of 2026-09-16 (icon over name, the accent on the left
  edge), on a desktop.
- Written overnight's per-course summary (2026-09-13).
