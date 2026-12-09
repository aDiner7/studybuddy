---
title: The landing page's card shows the next member number, live, and tilts like the member card
date: 2026-10-04
status: accepted
owner: Ari
---

# The landing page's card shows the next member number, live, and tilts like the member card

Adds to [The landing page leads with the community](2026-10-04-the-landing-page-leads-with-the-community.md), whose honesty rule it keeps: the card stops being a labelled example and shows a real number.

## Decision

- The hero card reads "Next member no." with the number the next member will be given: `members_so_far()` plus one. The counter only goes up and a deleted member's number is retired (migration 0080), so counter plus one is exactly what the next first finished run claims, never a count of rows.
- `GET /member/next` returns `{"next": n}` and nothing else. The server keeps the value for 30 seconds (`site.NEXT_FOR`), so the page and the door ask the database at most once in that time, and the response may be cached for as long.
- The page asks the door every 30 seconds while its tab is in view. When the number changes, it rolls in (opacity and transform, 250 ms). Reduced motion swaps it without the roll.
- The card tilts toward the pointer with a glare, as the dashboard's member card does (`member-card.js`), and rests at its old angle. Reduced motion leaves it flat. The tilt is a few lines in `site.js`, because the marketing page loads only its own script.

## Why

Ari, 2026-10-04: "Can the number displayed on the card be the next potential member number? So I'm number one. The next person will be number two", kept up to date as people join.

## The line under the card

"The next number up, updated as members join. It goes to whoever finishes a first run next." The number is a recent reading (held 30 s), and numbers go to whoever finishes a first run next, not to whoever signs up next, so the card promises nothing to the visitor reading it. If the database cannot be read, the page keeps the last number it saw for up to five minutes (`STALE_FOR`), then shows none, and never fails for it; one visitor at a time tries the database, at most once per 30 s, and nobody waits behind them. A kept number is served `no-store`.
