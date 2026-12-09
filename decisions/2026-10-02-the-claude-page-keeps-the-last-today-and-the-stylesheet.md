---
title: "The Coast page in Claude keeps the last Today and the stylesheet in the browser"
date: 2026-10-02
status: accepted
owner: Ari
---

# The Coast page in Claude keeps the last Today and the stylesheet in the browser

Ari, 2026-10-02: "can we make the dashboard faster". A load took about 10 s. The server's
share was about 1.5 s (`site_assets` 58–70 ms, `page "/"` 0.7–1.4 s in the Fly logs); the rest
was claude.ai's connector round trips carrying about 470 KB of stylesheet and scripts.

## Decision

- The page keeps the last Today and the stylesheet in the artifact's own browser storage
  (that viewer's browser only). It draws the last Today at once, then the fresh one; the
  fresh one is not drawn over a page the student has already moved to.
- `site_assets` takes `have`, the version the page holds; for that version it answers
  `{"version", "same": true}` and nothing else.
- The stylesheet check and Today are asked for at once, not one after the other.
- `#timing` on the page's link shows how long a load took and from where.

## Measured (mock connector, 2 s a call)

First load 2.7 s, both calls together. Reload: the last Today in 6 ms, then the fresh one at
2.0 s with the stylesheet kept.
