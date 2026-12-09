---
title: "Preferences live in a Settings card, and text size is one of them"
date: 2026-09-07
status: accepted
owner: Ari
---

The dashboard has a **Settings** section on the Status page: one card, one
row per preference, label left and control right, in the shape of an iOS
Settings group. It holds Appearance (System / Light / Dark), Text size,
the "I study on Shabbat" button and the morning / afternoon / evening
control.

**What happened.** Ari, 2026-09-07: cater for text resizing and reading
preferences after Apple's Dynamic Type, so everything stays proportionate;
and get rid of the text above and below the Shabbat and study-time
controls, labelling that area Settings, where every adjustment is made.

**Text size.** Seven steps, Apple's xSmall to xxxLarge, as multipliers of
Large: `.824 .882 .941 1 1.118 1.235 1.353` (the Body style's 14, 15, 16,
17, 19, 21 and 23 points). One multiplier on the root, `html{font-size:
calc(100% * var(--type,1))}`, and every `font-size` in the sheet in rem, so
every role moves together and the hierarchy holds. Sizes under 12px are
`max(11px, …)`: Apple's floor, kept at xSmall. Layout margins, radii and the
grids stay in px on purpose, as Apple's do: text scales, layout adapts. The
accessibility sizes (up to about 3x) were considered and left out; a dense
board breaks past 1.35x. The choice lives in `localStorage` under the
2026-09-04 theme rule (every access inside a `try`), read back before the
stylesheet so the page never paints at the other size first.

**What moved.** The theme switch left the header for the card. The Shabbat
button and the study-window control left the Study plan card, which keeps
only the slot count and the one-line stance the button rewrites. The rule
paragraph above the controls and the footer that named
`scripts/study_plan.py --shabbat`, `--window` and the phone's `shabbat.txt`
are gone from the page.

**What this supersedes.** The part of
`2026-09-06-when-in-the-day-is-a-preference-beside-shabbat.md` that had the
panel name the command and the phone file. Both still work and ONBOARD.md
still documents them; the page stops advertising them. The hidden-until-
the-store-answers rule for the two study controls is unchanged.
