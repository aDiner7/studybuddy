---
title: The chosen pill slides
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-30, with transitions.dev's sliding tabs pasted: "for all our
filter pills can we". Asked whether that brings back the tab slide he removed
the day before for feeling laggy, he chose the slide at 150 ms rather than the
snippet's 250.

Where a pill marks one choice out of several, the pill's ground slides from
the old choice to the new one: 150 ms, `cubic-bezier(.22,1,.36,1)`.

- The bars: the Inbox filter and the Upload filter (`.ibf`), Settings' theme
  control (`.seg`), a class's tab bar on a laptop (`.ftabs`; the phone's
  dropdown stays as it is), and the phone's floating bar (`.tabs`).
- Only the ground moves. The label's colour, the tab's content and the page
  change at once, so nothing waits on the motion.
- It moves only on a pick. On load, on a resize, when a label's width changes
  and when a bar comes into view it is put in place at once.
- `width` is animated beside `transform`. DESIGN.md allows opacity and
  transform; this is the one exception. The pill is absolutely placed and
  empty, so the layout it costs is its own box, and `scaleX` would bend its
  round ends.
- One implementation: the script puts a `.slide` in each bar and sizes it to
  the chosen label; the stylesheet holds the timing under
  `prefers-reduced-motion: no-preference`. Without the script the chosen label
  keeps its own ground, as before. The radios and labels are unchanged, so the
  keyboard and a screen reader meet what they met before.

Not included: Settings' nights, where several are on at once and one pill has
nowhere to slide; the rail and Settings' section list, which are rows.

## Supersedes

The "switching tabs" line of
[No motion on what is clicked often](2026-09-29-no-motion-on-frequent-actions.md),
for the phone's bar and a class's tab bar: the mark slides
again, at 150 ms where the removed one took 200. The rest of that decision
stands.
