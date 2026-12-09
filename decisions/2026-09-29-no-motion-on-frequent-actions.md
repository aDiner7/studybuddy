---
title: No motion on what is clicked often
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-29, after the light-motion pass: "still a bit laggy". Measured
in headless Chrome on the seeded page, a tab switch costs about 2 ms either
way and the motion added under 1 ms a switch, so the lag was not work: it
was waiting. The tab mark took 200 ms to land, a label held its old word
120 ms, Settings and the menus faded in from nothing.

Motion now marks only one-off moments; what a student does many times a
visit happens at once:

- No motion: switching tabs (rail, class tabs, Settings' list), Settings'
  phone category and way back (which still stays on the page), label
  changes (Copied, Send to, the recorder), the notes arriving, the phone
  menu, the ask and feedback boxes.
- Kept: Done's check and the line's 150 ms fade, the Inbox number, Saved,
  the switch, the shake, the tooltip, the study-day check, the chevron
  lean on hover, and Runs' turning mark.

## Supersedes

The tab slide, Settings slide, label swap, notes fade and menu/box entries
of [Motion stripped to light](2026-09-29-motion-stripped-to-light.md).
