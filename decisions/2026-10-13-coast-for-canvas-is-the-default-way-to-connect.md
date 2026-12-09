---
title: Coast for Canvas is the default way to connect Canvas
date: 2026-10-13
status: accepted
owner: Ari
---

Ari, 2026-10-13: "default", "yes to the listing", "mock-up first", then "approved, build it" on the mock-up
(https://claude.ai/artifact/8cNns9J7bXSzWbwy8rdeyj).

Builds on [A Chrome extension reads Canvas where tokens are forbidden](2026-10-12-a-chrome-extension-reads-canvas-where-tokens-are-forbidden.md),
which made the extension the way in only where a school forbids tokens. It is now the first way offered to
everyone: no school's token switch can cut Coast off for a student who connected this way. The access token
stays, folded under "Use an access token instead", for a browser that is not Chrome.

Onboarding is three presses, all on Coast's pages: Add Coast to Chrome (the Web Store listing); the extension
opens Connect Chrome to Coast? by itself once installed, which hands it the school's Canvas address so nobody
types it; the page then follows the first send live (/canvas/ext/status) and names the classes found. A
browser that has the extension is offered Connect straight away. Signed out of Canvas, the extension sends the
moment a Canvas page loads again.

The order flips only when the listing is live: `COAST_EXTENSION_URL` (the Web Store address) unset keeps the
Connect Canvas step token-first with the extension as the fallback line, so no student is sent to a listing that
does not exist yet. Ari owns the Chrome Web Store developer account and the submission.
