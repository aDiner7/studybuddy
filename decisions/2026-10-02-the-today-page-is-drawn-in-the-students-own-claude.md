---
title: "The Today page is drawn in the student's own Claude, as Coast draws it"
date: 2026-10-02
status: accepted
owner: Ari
---

# The Today page is drawn in the student's own Claude, as Coast draws it

Ari, 2026-10-02: a student who signs up and connects Claude should be able to stay in
Claude, with a dashboard that looks exactly like Coast's hosted one.

## Decision

- Two door reads, no new tool (the doors decision of the same day): `coast_read`
  `dashboard_page` returns a short page for the student's Claude to publish as given, with
  the `mcp` capability it declares; that page calls `coast_read` `dashboard`, which returns
  the hosted Today tab's HTML (`dashboard.render(..., only_today=True)`) and `coast.css`
  with its two fonts inlined as data URIs.
- Coast renders and Claude copies nothing by hand: `coast.css` is 194 KB, too large for
  Claude to retype without drift, so the page fetches it as it loads.
- Read-only first: every form, button and script is taken out; a rail tab becomes a link
  to that tab on the hosted site; every link opens Coast's own site in a new tab.
- Today only. Behind the agent-path switch: anyone not on it is refused.
- Checked before building: an artifact page applies a `<style>` it creates at runtime,
  with data-URI fonts (both fonts loaded, 1754 rules), and a 433 KB payload renders
  identically to the hosted page.

## Not decided

Buttons that work inside Claude, other tabs, and whether claude.ai caps how large a
connector answer a page may receive (433 KB here, untried live).
