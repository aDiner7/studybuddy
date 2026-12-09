---
title: Setup hands over to Today through a thinking line
date: 2026-10-01
status: accepted
owner: Ari
---

## Decision

Ari, 2026-10-01, with transitions.dev's thinking states pasted: "after a user
onboards let run this for a few seconds".

When setup finishes (Canvas, the feed, the agent's first call), or the student
presses "Open your dashboard" before that, the wizard no longer goes straight
to Today. `GET /onboarding` answers once with a bare
page: one dim line centred on the ground, a highlight sweeping its glyphs,
changing twice, and after five seconds the page goes on to Today by itself.

- The lines: "Reading your Canvas…", "Building your week…", "Opening Today…",
  1.6 s each. Asked whether the lines should say only what is true at that
  moment, Ari chose the thinking style. Nothing is computed in those seconds;
  the first two lines describe work already done. It is five seconds of wait
  added on purpose, once a student.
- No blur. The snippet blurs the swap; asked, Ari kept
  [Motion stripped to light](2026-09-29-motion-stripped-to-light.md). The swap
  moves opacity and transform, 150 ms, the incoming line 50 ms behind.
- The shimmer is a 2 s loop on `background-position`, clipped to the text:
  outside "opacity and transform, at most 250 ms". It is the exception here,
  as Runs' turning mark is: a loading mark on a one-off moment, one line of
  text, nothing clicked.
- Colours are the page's own: `--dim` for the line, `--ink` for the sweep, so
  both themes carry it. The snippet's greys vanish on the light ground.
- Less motion: no shimmer, and the words change at once.
- Once: a cookie on `/onboarding` naming the student, for a year. A second
  visit goes straight to Today; a second account in the same browser gets its
  own.
- "Open your dashboard" leaves the same way. Ari pressed it in the sandbox the
  same day and expected the line: the wizard's link now goes to
  `/onboarding?go=1`, which shows the line (once, the same cookie) and then
  Today, whether or not setup is finished. A student who left early that way
  does not see it a second time when the agent's first call lands.
- The leaving is the page's meta refresh, not the script: with scripts off the
  first line stands for five seconds and Today still opens.

## Changes

The redirect in [The run is a Do my work press and the night is optional](2026-09-28-the-run-is-a-do-my-work-press-and-the-night-is-optional.md)
for a just-finished student: one page stands between the wizard and Today.
