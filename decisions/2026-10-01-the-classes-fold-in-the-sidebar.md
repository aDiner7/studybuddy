---
title: The classes fold under their head in the sidebar
date: 2026-10-01
status: accepted
owner: Ari
---

## Decision

Ari, 2026-10-01, with transitions.dev's accordion pasted: "put all the classes
in the left side panel in a drop down menu. the same way claude interface
works with projects and sessions". Asked which shape, he chose one fold: the
sidebar's "Classes" line is the head, a chevron at its right, and the class
rows fold away under it. A class is still one click and still opens its
Assignments. Asked how it moves, given that folds happen at once and motion is
opacity and transform only, he chose the snippet's height and chevron without
its blur.

- **Where.** The sidebar from 1100px only. The 80px rail and the phone's bar
  are as they were: the head is not shown there and the classes are never
  folded.
- **Open on load, every load.** Folded, a class is two clicks from Today, and
  a click is the cost this tool exists to remove. The fold holds across tabs
  within a visit, since the tabs are radios and the page does not reload;
  nothing is stored.
- **Motion, 250 ms, `cubic-bezier(.22,1,.36,1)`, only under no-preference.**
  The panel's one grid row goes 0fr to 1fr, so no height is measured; the rows
  fade; the chevron flips from a v to a ^ with `scaleY(-1)`. No blur.
  `grid-template-rows` is the second exception to "opacity and transform",
  after the pill's width.
- **No script.** A checkbox before the head (`#clfold.rclin`), the head its
  label, the panel reached with `~`. It is not an `openin`: a click anywhere
  else shuts those. Folded rows are `visibility:hidden`, so a screen reader
  does not read classes that are not shown.

## Supersedes

"Folds happen at once" in
[No motion on what is clicked often](2026-09-29-no-motion-on-frequent-actions.md),
for this one fold. Every other fold, tab and menu still happens at once.
