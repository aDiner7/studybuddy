---
title: New students set up Coast in Muse, from one pasted prompt
date: 2026-11-09
status: accepted
owner: Ari
---

# New students set up Coast in Muse, from one pasted prompt

## Context

`2026-11-09-claude-coast-runs-until-ari-retires-it` keeps Claude's Coast running until Ari retires it. Onboarding
still offered only Claude and ChatGPT, though Muse is the agent Coast is built for. Ari, 2026-11-09: onboarding
"doesnt give the muse connector which is the only one it should", and asked that it hand the student a prompt to
paste into Muse so Muse does the rest. Muse adds a custom MCP server when asked to in a chat (Ari, same day).

## Decision

1. **A new student sets up in Muse only.** On the agent path, a student who has picked neither Claude nor ChatGPT
   and has no agent yet sees two steps: Connect Canvas, then Set up Coast in Muse. There is no app picker.
2. **Canvas stays on the site.** The Canvas token carries the student's whole Canvas and is never asked for in a
   chat. A Muse that calls before Canvas is linked is told to send the student back to the site.
3. **One prompt does the rest.** The step shows one line to paste into Muse: add Coast's `/mcp` as a custom MCP
   server, then set me up. Muse's whoami carries `SETUP_NEXT_MUSE`: ask the study time and save it with
   `coast_write "setup"` (the writes the site's questions page makes), offer to hide classes the student will never
   study (`hide_course`), do the first run, then offer the nightly schedule.
4. **No dashboard at the end.** Once Muse has called, `/onboarding` says the student is set and to talk to Muse,
   with the prompt to paste again. It links to no dashboard or Settings.
5. **Everyone else is served as before.** A student who picked Claude or ChatGPT, or whose Claude or ChatGPT has
   already called, keeps their steps, their page and their dashboard. This does not retire Claude's Coast.

## What it costs

A new student cannot choose Claude or ChatGPT from onboarding. Muse's own wording for adding a connector and its
Connect screen are assumed from Ari's account, not walked by Coast; the live paste into Muse is owed.
