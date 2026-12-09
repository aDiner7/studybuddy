---
title: The dashboard code is deleted
date: 2026-11-22
status: accepted
owner: Ari
---

# The dashboard code is deleted

Builds on `2026-11-22-coast-runs-in-muse-chatgpt-and-claude-with-no-dashboard`, item 4: the page was switched off
first, and its code goes later, on its own train. This is that train's change. It lands only once the switch-off
(train 96) is deployed.

## Deleted

1. **The page-only doors.** `tools.NO_PAGE` and `NO_PAGE_TEXT` go, along with every door they named and its
   function: reads `dashboard`, `dashboard_page`, `page`, `site_assets`, `backdrop`, `run_kit`, `run` and
   `ask_history`; writes `form`, `page_error`, `ask_turn`, `artifact_link`, `first_run`, `nudge`, `job_fit` and
   `write_job`. Their argument models and the helpers only they used go too: `dashboard_shell`, `_stylesheet`,
   `ON_THE_PAGE`, `PAGE_RULES` and `tools.SITE`. A removed door now gets the answer for any `what` Coast does not
   have ("Coast has nothing called ... It has: ..."), logged as `unknown what` under the door's own name, in place
   of "Coast has no page", which was logged as `no page`.
2. **The page.** `static/claude-dashboard.html`, `claude-runner.js`, `claude-ask.js`, `claude-shortcut.js` and
   glass Today's four skies (`static/sky/`).
3. **The connector's way of drawing the site for the page.** `inclaude.Site` with its `PAGES`/`FORMS` allow-lists,
   and `auth.connector_session`, which only it called.
4. **The tests that covered only these.** Tests of behaviour that outlives the page are kept.

## Kept

- **What other code still uses in `inclaude.py`.** That is `from_claude` and its header and `proof`, `BROWSER_GATE`,
  and `heavy`, which still keeps `mock_exam` and `revise` off the event loop. The Careers approve and voice routes,
  `/memory`, onboarding and the browser gate call them. Taking those guards out is a change to Careers, and this
  change does not touch Careers. Nothing sends the header any more.
- **`submit_job_fit`.** It is Careers' own tool; only the page's `job_fit` door to it is gone.
- **The tables, columns and scope names**, as the Mac deletion did (`2026-11-15-coast-for-mac-is-deleted`). That
  includes `ask_turns` with its 30-day prune, `preferences.artifact_url` and `nudged_at`, and `calls.PAGE_ONLY` and
  `UNLOGGED`, which the call log still checks.
- **Untouched:** the account page, Careers, the admin pages, `dashboard.py`, `coast.css` and `coast.js`.

## Accepted cost

A page a student published before the switch-off now gets "nothing called" where it got "no page". Its calls are
logged under the door's name, not as page calls, so one of them can count as an agent's first call (the
milestone, and the free week where the paywall is on). That can happen only for a student whose agent never
called Coast, and a page is published only by an agent that did. Train 96, the switch-off, went live as Fly
v696 on 2026-11-22.
