---
title: The phone bar is a floating pill
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

On a phone the bar is a floating pill above the bottom edge, after
rit3zh's tab bar (x.com/rit3zh/status/2055991350336934000), no longer a
strip across the foot of the screen.

- **Icons only, but the current tab.** The current tab sits in a pill of
  its own with its name beside the icon; the others are icons, their names
  read aloud but not shown.
- **Classes grows a panel.** Tapping Classes grows the pill upward into a
  panel listing the classes; picking one opens its tabs on Assignments and
  closes the panel. Tapping Classes again, a tap outside or Escape closes it.
- **Only Classes has a panel.** Today, Assignments and Inbox switch pages.
- **The Classes list page and its "‹ Classes" link go**, with the `cl-pick`
  radio: the panel does their job.
- **Phone only.** From 900px the rail and the sidebar are unchanged.

Supersedes the list page of
`decisions/2026-09-29-one-classes-icon-on-the-phone.md`; its one Classes
icon, and the bar's four tabs while Status is shelved, stand.

## How

A `clmenu` checkbox, one of the `openin` boxes coast.js already closes on
a pick, a tap outside or Escape, and the panel after it, last in the bar.
The current tab is the label carrying `aria-current`, which the server sets
and `sync()` keeps in step. No backdrop blur, which the video has: `2026-09-29-motion-stripped-to-light`
says no blur on anything, so the pill is a 94% tint of the ground. Nothing animates: the panel opens at once, as `2026-09-29-no-motion-on-frequent-actions`
has the phone menu. No new query.
