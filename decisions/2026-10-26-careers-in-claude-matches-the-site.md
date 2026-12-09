---
title: Careers in Claude matches the site
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26, after Up next, Tracker and Info went live (v596): "the html dashboard needs to match aesthetically
and functionally". The page Claude draws (claude-dashboard.html, through the connector) showed Up next alone: no tabs,
no This week, no Tracker, and Info folded under the jobs.

**Decision.** In Claude, Careers is drawn as on the site: the three tabs, each a page the connector opens
(`inclaude.PAGES` gains `/careers/tracker` and `/careers/info`), This week and its messages to send, the same rows.
What stays on Coast's own site, as Ari chose the same day: approving an application (security review, 2026-10-17)
and setting an application's status, since the agent drives the page in Claude. Tracker in Claude shows the status
and a "Change it on Coast" link; Info in Claude says the resume upload and the voice are done on the site, whose forms
the connector does not carry.

**Supersedes** the line of `2026-10-26-careers-is-up-next-tracker-and-info.md` that the page in Claude has no tabs
and folds Info under it, and the 2026-10-24 plan's choice to leave This week off the page in Claude.
