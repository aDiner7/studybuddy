---
title: "The free trial opens at the agent's first call, and the admin's signals stay true in Claude"
date: 2026-10-02
status: accepted
owner: Ari
---

# The free trial opens at the agent's first call, and the admin's signals stay true in Claude

Supersedes [The free week opens at sign-up with no card](2026-09-29-the-free-week-opens-at-sign-up-with-no-card.md)
on when the week starts. It is still ten days and still needs no card. The first finished run
still restarts the ten days ([setup asks the goal and the trial counts from the first run](2026-09-29-setup-asks-the-goal-and-the-trial-counts-from-the-first-run.md)).

Ari, 2026-10-02: "users trials need to begin once their agent is connected not from when they
first sign in", with fixes 1–3 to the admin page for students who use Coast in Claude.

## Decision

- **The trial.** A `waitlist` account's ten days open at its agent's first call
  (`calls.ON_CONNECTED`, from the `agent_connected` milestone), or at its first work call if
  that comes first (`tools.OPEN_WEEK`, in the drafting gate). Signing in, a page load and the
  setup page open nothing. The week opens once per account, enforced by the `open_week` door.
  Trials already running keep their end dates (Ari).
- **What counts as the agent (fix 1).** Any call the student's Claude makes, asking for the
  dashboard included. The Coast page's own calls (`page`, `site_assets`, `form`, `run_kit`,
  `dashboard`, `page_error`; `calls.PAGE_ONLY`) are logged but stamp no `agent_connected`,
  so they neither tick the funnel nor open the trial. Do my work's work calls count.
- **Last used (fix 2).** The admin's "Last sign-in" column is "Last used": the Claude page
  opens a short session of its own, so the column is any use, on the site or in Claude.
- **Script errors (fix 3).** The Claude page reports its own errors through `coast_write`
  `page_error` into `client_errors`, marked "Coast page in Claude", five per load and the
  site's 30 a day.
