---
title: "Contrast pass: secondary text, the accent as text, tints as text, state icons"
date: 2026-09-25
status: accepted
owner: Ari
---

## What changes

A WCAG check of `coast.css` against its own grounds found pairs under
4.5:1 that students read every day. Ari asked for the fixes first, before
the Today redesign (the "Coast redesign" canvas of 2026-09-25), because
they are small, low-risk and reach every page.

- `--dim` goes from ink at 55% to 64% (3.8:1 to 5.1:1) in light and 50% to
  60% in dark; `--faint` from 38% to 50% light, 34% to 45% dark.
- Words in the accent's colour use `--accent-ink` (#166fae, 5.1:1): the
  accent itself is 3.6:1 on the cream ground. The filled primary buttons
  (setup, connect) are `--accent-ink` under ground-coloured text, and the
  done step's mark likewise (its white check was 1.9:1 on the dark accent).
- The next class's name and "Next class" label use `--c<n>-ink`: each tint
  darkened to 4.5:1 on its band in light. Tints 2, 3, 4 and 6 were 2.1-2.9:1
  at 44px. Blocks, dots and edges keep the tints as they were.
- `--clear` darkens from #1f8a55 (4.1:1) to #1a7a4a (5.1:1), the green Ari
  first picked for the marketing page.
- The brass countdown pill's text is `--ground`, not white (1.8:1 in dark).
- The countdown pill carries a clock and "Draft ready" a check, so red,
  brass and green are never the only signal.

## What does not change

The ground, ink, accent, red, brass and the eight tints as fills. No layout
change. The local build's skin (`scripts/build_dashboard.py`) is untouched
in this pass.
