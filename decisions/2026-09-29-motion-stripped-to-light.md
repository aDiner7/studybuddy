---
title: Motion stripped to light
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29, on the live motion: "it looks like shit, its laggy", then
"strip to light motion". The cost was layout and paint every frame: folds
and notes animated their height, a Done line collapsed its height, the tab
mark moved by left/top/width/height, and blur filters ran on whole sections
and notes.

- Folds (`<details>`) snap open and shut again; the notes land when fetched
  with a 200 ms fade. No height animates anywhere.
- No blur on anything.
- What stays moves only opacity and transform, 120 to 250 ms: the tab mark
  (now a transform), the Done check and a 150 ms fade of the line, the
  Inbox number, the label swap, the switch, the shake, the menu and boxes,
  Settings' phone slide, the tooltip, Saved, the study-day check and the
  chevron lean. All under no-preference, as before.

## Supersedes

The fold, notes-growth and blur parts of
[Motion from transitions.dev](2026-09-29-motion-from-transitions-dev.md).
