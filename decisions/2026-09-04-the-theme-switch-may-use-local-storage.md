---
title: "The theme switch may use localStorage, inside a try"
date: 2026-09-04
status: accepted
owner: Ari
---

The dashboard has a System / Light / Dark switch in its header. The choice
is stamped on the root as `data-theme` -- the attribute the palette already
keyed on for the artifact viewer -- and kept in `localStorage`, read back by
a script that runs before the stylesheet so the page never paints in the
other theme first.

**What happened.** Ari, 2026-09-04: "why is there no button to select
light/dark mode on the dashboard?" There was none because nothing ever set
`data-theme` except the artifact viewer; opened from disk or the local
server, the page could only follow the device.

**What this supersedes.** The Shabbat button's rule that the page never
touches client storage (`tests/test_shabbat_button.py`, "the origin refuses
these; the first button died on them"). That rule was written when a bare
`localStorage` access killed the whole script in the artifact origin. The
switch keeps the substance -- a throwing origin must not take the page down
-- by wrapping every access in a `try`, and the test now checks exactly
that instead of banning the word. The Shabbat decision itself still lives in
the viewer's document store, not in local storage; nothing about it moved.

**Why not the viewer's store.** It exists only inside the artifact viewer.
A theme choice made on the phone from a local copy has nowhere else to go.
