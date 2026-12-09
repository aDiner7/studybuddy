---
title: Coast is built for Muse first, and Muse is what its marketing sells
date: 2026-11-08
status: accepted
owner: Ari
---

Ari, 2026-11-04: "We are building purely just for muse and tailoring codes
for muse." Ari, 2026-11-08, on the content plan: "we building for muse now,
not claude."

## Decision

1. Muse (Meta's agent) is Coast's first agent. New school and Careers work
   is designed for Muse first; Claude and ChatGPT stay supported and are
   not removed.
2. Coast's public content (TikTok, Reels, the site's hooks) sells Coast as
   something that runs in Muse.
3. This supersedes `2026-10-03-muse-is-retired`, which removed Muse because
   it could not hold the Coast page. What changed since: Muse drew a page in
   chat in the 2026-10-27 spike, it calls whoami and has worked Careers, and
   Ari and Muse write to each other through Coast (2026-11-04). The
   2026-11-03 decision that a self-registered Muse may do school work through
   the connector sits on branch feat/muse-whoami-rules, not yet merged.

Ari approved this on 2026-11-08.

## Not decided here

- Whether Muse becomes the default agent in the setup wizard and Settings
  (today Claude is the default).
- The page Muse shows: the 10-27 spike showed Muse drawing a page in chat;
  parity with the Claude page is its own plan
  (`00-inbox/2026-11-03-tailor-coast-for-muse.md`).
- Opening Careers beyond invite-only (decision 2026-10-24).

## What it costs

The landing page (`static/site.html`, `site.md`) names Claude and never
Muse; a student arriving from a Muse post meets a page that doesn't name
Muse until it is updated. The Muse connect path for a student has not been checked
live.
