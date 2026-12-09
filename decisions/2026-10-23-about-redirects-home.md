---
title: /about redirects home
date: 2026-10-23
status: accepted
owner: Ari
---

`/about` served the landing page a second time, so a signed-in student could
still open it: `/` is the app once a session exists. The public site had no
about page of its own. The two addresses were the same document, and the
logos on the other public pages pointed at the copy.

`/about` now redirects to `/` with 301. The public pages share one header
and one footer, and every logo on them points at `/`. Launchpad keeps the
bar and the footer it had, because those carry its contact mailtos.

This supersedes the signed-in half of item 2 of *Earn is in the marketing
page's top bar, and the Earn page has a way back* (2026-10-01): Back to
Coast on the signed-in Earn page goes to `/`. It supersedes the line in
*The landing page leads with the community* (2026-10-04) that names `/about`
as the marketing page beside `/`.

**What it costs.** A signed-in student cannot open the marketing page
without signing out. The dashboard no longer links "About Coast". A creator
on `/earn` who presses Back to Coast lands on `/`, which for an account
with no Canvas link is the wizard.
