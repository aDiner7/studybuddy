---
title: The sign-up flow wears the landing page
date: 2026-10-08
status: accepted
owner: Ari
---

## Decision

Every page a student meets on the site between the landing page and Claude wears
the landing page's look: sign up, setup (Connect Canvas, Add Coast, Meet Finn and
the handover), the connector consent screen and its hand-back, and the signed-in
page with /open. Always black, whatever the student's saved theme; the landing
page's own sky (site.css `.sky`, stop for stop) behind the top of the page with its
fade into black; Inter at 400 for headings; white pill buttons; the sheet as the
landing page's dark glass frame. The Instagram follow on Meet Finn is drawn as the
member card. The signed-in page is one button, then Download, Sign out and Delete
as rows, Delete in red.

Inside Claude, setup keeps the app's look and the student's theme.

Chosen as option E on the "Coast Unified Style" canvas
(https://claude.ai/artifact/AnnaGNKgHNRe6VL38yawun), after A (the app's dark
ground), B (all cream), C and D (white with the sky) were drawn.

## How

`static/skin.css`, scoped to `html[data-skin=site]`, which `_page(skin=True)` and
`_handoff` set; the setup route sets it unless the request carries the in-Claude
header. No markup changes except the signed-in page's rows. `test_site_skin.py`
holds the sky to site.css's.

## Why

The page map of 2026-10-07 found three looks in one journey: black marketing,
cream sign-up and setup, and a third for the signed-in page. A student met all
three in their first two minutes.
