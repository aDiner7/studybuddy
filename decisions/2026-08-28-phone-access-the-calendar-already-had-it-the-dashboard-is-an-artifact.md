---
title: "Phone access: the calendar already had it; the dashboard is an artifact"
date: 2026-08-28
status: accepted
owner: Ari
---


**The schedule was already on his phone.** All 267 class sessions are in Google
Calendar, so the native Calendar app shows them with rooms and times. That is the
view he will check most often, and it needed nothing.

**The dashboard is published as a private Artifact** — a real URL that opens on a
phone. `https://claude.ai/code/artifact/5c11a1ce-...`

**Same file, both uses.** The artifact publishes the *generated* dashboard rather
than a hand-written copy, so there is one source and the two cannot diverge.
That forced the generator's output to be good enough to publish, which it now is.

**Design brief, recorded so a later regeneration keeps it:** cool ink neutrals
with a deep timetable blue (`#2f4b7c`) and brass for attention — deliberately not
the warm-cream-and-terracotta look that AI-generated pages default to. Fraunces
for the page name only, IBM Plex Sans for UI, IBM Plex Mono for every time and
count, because a timetable lives on tabular numerals. Mobile-first single column,
two columns above 720px.

Themes are defined token-level on bare `:root` with `prefers-color-scheme` and
`[data-theme]` overrides, so the page holds on a phone in either mode. Google
Fonts is the only external host, which is the one the artifact CSP admits.

**Staleness was the real objection to an artifact, and it is solved.** An artifact
is a snapshot and the launchd job cannot republish it. But the 07:09 *Claude*
task can — its prompt now rebuilds the dashboard and republishes it to the same
URL by passing `url`. So the phone view refreshes every morning alongside the
homework drafting.

**Consequence to remember:** publishing without that `url` creates a *separate*
artifact. The URL is written into the scheduled task's prompt for exactly this
reason.
