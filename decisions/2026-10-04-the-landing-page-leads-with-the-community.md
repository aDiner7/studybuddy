---
title: The landing page leads with the community, and the technical sections move to /how-it-works
date: 2026-10-04
status: accepted
owner: Ari
---

# The landing page leads with the community, and the technical sections move to /how-it-works

## Decision

Coast is a community; the connector that prepares a student's schoolwork is
the means of building it. The marketing page at `/` (and `/about`) now leads
with the community: founding members, what we believe, what members get, and
an invitation to be one of the first. What Coast does every night, the
dashboard demo, the setup steps and the questions about the AI line and data
move, unchanged, to a new page at `/how-it-works`, linked from the bar, the
membership panel and the footer.

The hero's dusk sky (slate, mauve, rose and rust) is redrawn in the app's own
blue: navy into ocean blue with a `#7cc4ff` horizon, the dashboard's accent.

## Why

Ari, 2026-10-04: the page should place the emphasis on the community and put
the technical detail on a page of its own; the purple-brown sky did not match
the Coast palette.

## The honesty rule

There is no community to show yet, so the page claims one that is starting
and shows nothing it lacks: no member count, no member wall, no testimonials.
The hero's member card says "0001" and is labelled as an example. Statements
about the community are either true now (it is new, numbers go in order and
are kept) or phrased as what the first members will shape. When there is
something real to show, it replaces the example rather than sitting beside
an invented one.

## Implementation

`src/coast_server/static/site.html` (landing), `static/how-it-works.html`
(new), served by `site.html()` and `site.how()`. Both are edited in this
repo, as the pages have been since PR 66: the coast-site-design build no
longer matches what is served, so `scripts/site_sync.sh` would overwrite
these changes with an older page until that repo is brought up to date.
