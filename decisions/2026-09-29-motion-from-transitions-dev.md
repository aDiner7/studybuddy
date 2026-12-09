---
title: Motion from transitions.dev
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29, after a pass over the 32 transitions at
https://github.com/Jakubantalik/transitions.dev: "go, do all of them", then
"proceed, all 8" once told this overturns DESIGN.md's motion rule. The
library's timings and curves, rewritten into `coast.css` and `coast.js`; no
dependency, no markup change on the server.

- **Folds** (every `<details>`: Inbox, the other messages, Read notes, quiz
  answers, Delete my account) grow from the summary to the whole and back,
  250 ms, what is inside fading through a 2px blur. A link inside a summary
  still navigates.
- **The notes** wait behind a four-line pulsing skeleton, then arrive through
  a blur while the box grows to their height.
- **Waiting lines** on the recorder ("Uploading…", "Transcribing…") shimmer.
- **A label that changes** (Copied, Send to Muse, the recorder's status)
  rises out and the new one rises in, 150 ms.
- **Done on a mail line** posts without a reload, draws a check where the
  button was, folds the line away and takes one off the count; a failed save
  posts the form as before.
- **The switch** travels with an overshoot, only once touched.
- **A wrong entry shakes**: an empty ask box, the recorder with no class, a
  refused Canvas token.
- **The current tab's mark slides**: the rail, the class tabs' underline and
  Settings' list, a copy of the wash or underline moved from the old tab to
  the new; where a tab has no mark at that width, nothing moves.

Everything moves only under `prefers-reduced-motion: no-preference`; the
script asks the same query. `test_every_animation_waits_for_no_preference`
holds the stylesheet to it.

Not taken: number pop-in, toast and checkbox (nothing in Coast changes a
number in place, raises a toast, or draws its own checkbox); Do my work's
"thinking" state (it hands off to the agent, Coast never waits); the hero
text reveal (the marketing site, a separate surface).

## Supersedes

DESIGN.md's "Motion. Colour transitions on links and tabs only. No reveals,
no lifts, no sliding pills."
