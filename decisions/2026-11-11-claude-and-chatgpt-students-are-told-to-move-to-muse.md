---
title: Claude and ChatGPT students are told to move to Muse, by their agent and on the signed-in page
date: 2026-11-11
status: accepted
owner: Ari
---

# Claude and ChatGPT students are told to move to Muse, by their agent and on the signed-in page

## Context

`2026-11-11-claude-coast-is-retired` left open what happens to students connected through Claude or ChatGPT. A
read-only count on production that day: 17 students had last called through Claude (7) or ChatGPT (10), 9 of them in
the last 14 days, most of them today, and none had ever connected Muse. Two students use Muse. Ari approved telling
them on 2026-11-11 ("Yes, build both").

A Muse sign-in reaches the same Coast account (the grant is per student), so nothing has to move: notes, memory,
settings, billing and queued work stay where they are. The move is one paste of the Muse prompt.

## Decision

1. **Their agent tells them.** `whoami` called by any agent but Muse and the Mac app carries `move_to_muse`
   (`tools.MOVE_TO_MUSE`): tell the student once, in the chat if they are there or at the end of the run's last
   message if not, with the Muse prompt (`onboarding.muse_prompt`), and keep doing the work until they move. The
   agent is known by its redirect (Muse) or client id (the Mac app), never by the name it registered, which is
   its own word (Codex, 2026-11-11).
2. **The signed-in page tells them.** `/` (the account page) shows a "Coast is moving to Muse" section with the
   prompt, a Copy button and Open Muse, to a student whose last call was Claude or ChatGPT.
3. **Muse takes over a setup left unfinished.** Muse's whoami gives Muse's setup steps to any student whose setup
   is unfinished, a Claude or ChatGPT student's included. This replaces train 50's rule (Codex) that Muse as a
   second connector never takes over a Claude student's setup; `tools.muse_setup` is removed.
4. **Muse's night is Muse's own.** whoami stops offering the nightly schedule once a night report has come from the
   caller's own app: ChatGPT, Muse, or any other. Only a call proven Muse's by its redirect is logged as `Muse` (`calls._label`); a client that only names itself
   Muse is logged `unverified …`, as one naming itself ChatGPT is (Codex pass 2),
   so Claude's nightly runs no longer hide the offer from the Muse a student moves to.
5. **Nothing is switched off.** Claude and ChatGPT keep working. A cutoff date, and an email to students whose agent
   no longer calls, are not decided here.

## What it costs

A scheduled nightly run is a new chat each night, so the agent may repeat the line every night until the student
moves. The site's `/onboarding` (`onboarding.muse_path`) still shows a Claude or ChatGPT student their old steps;
only Muse's chat sets them up. The notice asks the student to delete the old app's scheduled task once Muse runs their nights; one who
does not has Coast run twice a night. Muse rows logged before this change carry Muse's own name, so for one
night after it ships a Muse student may be offered the schedule again.
