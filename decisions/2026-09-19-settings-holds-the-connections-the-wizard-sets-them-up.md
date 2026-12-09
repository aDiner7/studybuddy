---
title: Settings holds the connections; the wizard only sets them up
date: 2026-09-19
status: accepted
owner: Ari
---

## What was wrong

`/onboarding` was doing two jobs. It was the first-run wizard -- four
numbered steps, one thing to do at a time (decision 2026-09-16) -- and it was
also the only place to manage a connection afterwards. Settings linked out to
it with the words "Calendar feed, Canvas token, connector and the nightly
schedule", and the nightly schedule was already in Settings, six lines above
that link.

So the duplication was real: the agent was chosen in Settings and connected on
the wizard, Sign out was on both, and a student who had finished setup months
ago was sent back through a setup screen to press Disconnect.

## What was decided

**Settings holds the connections. The wizard only sets them up.** Ari,
2026-09-19: "why do we have a separate page in settings for all the
connectors, it should be integrated into the settings page."

Settings gained a Connections section: Canvas, the calendar feed, the agent,
Google, recordings and the plan. `/onboarding` redirects to `/?tab=settings`
once Canvas is linked and a feed exists.

**One renderer per block, called from both surfaces.** `onboarding.py` now
exposes `canvas_block`, `feed_block`, `agent_block`, `google_block`,
`recordings_block` and `plan_block`. The wizard wraps the first three in a
numbered `_step`; Settings renders them as plain rows, because a student
reading Settings has finished setup and a checklist would be noise. Two
renderers for one connection would drift, and drift is what this decision is
repairing.

The extraction was proved inert: `render()` was hashed across fifteen states
before and after, and every hash is unchanged.

**The gate does not include the agent step.** That step reopens after three
quiet nights (decision 2026-09-17). Gating the redirect on it would drop a
settled student back into the wizard weeks later, which is the complaint
this decision exists to fix, with a delay on it. Canvas and the feed only.

It also yields to a one-shot secret: a rotate redirects to the wizard, which
still renders so the URL is shown, and hands over on the next visit.

## Two things this uncovered

**Every connector form pinned its return trip to `/onboarding`** -- the same
shape of bug as the sign-in redirect fixed the same day. They now take
`back`, which rides in `Setup.hidden`, the CSRF field every block already
interpolates; no block had to learn it had moved. Google's connect is a link
rather than a form, so its surface travels in the query string and then in a
cookie across the OAuth round trip.

**The one-shot cookies were scoped `path=/onboarding`.** A feed URL or helper
token is shown once and only its hash is stored. Rotated from Settings, that
cookie would never reach the dashboard and the secret would be lost for good.
The cookie path now travels with the destination: `/` for Settings, for the
120 seconds it lives.

## The stylesheet

The blocks' rules are scoped `.setup <thing>`, so the Connections section
carries `setup` as well as `conns` -- that is what makes the copy buttons,
the class list, the numbered how-tos and the disclosure triangles look like
themselves. The heading and body rules are scoped `main.page .setup ...` and
the dashboard's main is `main.cols`, so those are restated under `.conns`
rather than widened, which would reach every page. No cards, no chips: the
rows are hairline-separated, as DESIGN.md requires.

## Unchanged

A student who has not linked Canvas still sees one step and nothing else
(decision 2026-09-16). `/signup` still sends a signed-in student to the
wizard; it is a different entry point and is deliberate.
