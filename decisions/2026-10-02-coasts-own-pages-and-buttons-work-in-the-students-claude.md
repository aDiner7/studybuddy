---
title: "Coast's own pages and buttons work in the student's own Claude"
date: 2026-10-02
status: accepted
owner: Ari
---

# Coast's own pages and buttons work in the student's own Claude

Extends the Today page drawn in the student's own Claude (same day) to every page
and button, at Ari's word: "we need to add all the other pages and the buttons and
functionality".

## Decision

- The artifact page acts as a small browser for Coast. `coast_read` `page` runs the
  real hosted GET route for the student (`inclaude.Site`) and returns its body;
  `coast_write` `form` runs the real POST route, with Coast filling in the CSRF
  token, and follows the redirect. `coast_read` `site_assets` sends `coast.css`
  (fonts inlined) and `coast.js` once. No new tool.
- A route runs for the student on a 15-minute session minted for the connector
  (`auth.connector_session`), reused for 10 minutes and left to lapse.
- Allowlists, not a pass-through (`inclaude.PAGES`, `inclaude.FORMS`). Account delete,
  sign-out, Stripe, admin, onboarding, OAuth, Google connect, the connector's revoke,
  helper tokens, uploads and downloads never go through. Their forms become links to
  the page on the site, and their links point at the site.
- coast.js runs in the page (a script the page creates runs; checked live). The page
  routes its `fetch` and `form.submit()` calls through the doors, and takes off the
  listeners from the last page before running it again.
- Uploads go through the chat (Ari): in Claude, the Upload tab is a note telling the
  student to drop the file into the conversation, where Claude files notes with
  `notes_brief` / `submit_handed_notes`. Coast never holds the file, and no size cap
  applies. Pages drawn for Claude carry `x-coast-in-claude: 1`.
- Diagram images come inline as data URIs, because an artifact loads no image from Coast.
- Agent-path switch only.

## Cost

Home page through the door: 96 queries (the page itself is 85). A grade: 22.

## Security review (agent-skills:security-auditor, 2026-10-02)

- `/feed/add` is off the form list: its redirect carries the calendar feed's secret.
  A redirect off Coast is never handed back, only Coast's own address.
- A path with a scheme or a host is refused.
- `page`, `site_assets` and `form` run off the event loop (`inclaude.heavy`), so one
  student's page does not stall everyone; every other call runs as before. At most 12
  diagrams are inlined per page.
- A cached connector session that was ended (Sign out everywhere) is replaced on the
  first 403.
- Left open: `form` is an ordinary tool, so a prompt-injected Claude can press any
  listed button (the worst left is changing `/settings`, such as the run days). Tying
  `form` to the published page, for example with a nonce issued by `page`, is a follow-up.
