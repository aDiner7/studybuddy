---
title: The tutor and the help desk are the student's own agent, not a chat in Coast
date: 2026-09-28
status: accepted
owner: Ari
---

## What changes

Ari asked (2026-09-28) for something that helps a stuck student and acts as
a personal assistant and tutor. The answer is the agent the student already
connects: Muse on its free plan, or their own Claude or ChatGPT. Coast
gives that agent more to read through the connector it already exposes and
runs no inference of its own.

This replaces the in-app chat of `docs/chat-agent-spec.md` (draft,
2026-09-10), which ran on Coast's server against Ari's Anthropic key and
waited on a second inference exception. With the chat gone, that exception
is not needed.

## What is built

1. **A tutor read tool** on the connector: the student's own Coast notes and
   the course's own material for a course and chapter, so the agent teaches
   from what was assigned, not from memory (the Muse trial's *Into Thin Air*
   draft was about the book when the class read the 1996 article).
2. **A status read tool**: the last call from each connected agent, Canvas
   token health, the plan (billing), the queue, and parked items with the
   agent's own reason. "Why did nothing get written" gets a real answer.
3. **Tutoring lines in `INSTRUCTIONS`**, delivered at `initialize` so every
   agent picks them up on its next session: teach from the tutor tool, quote
   that course's AI policy, never answer questions from a quiz or exam that
   is open on Canvas. A draft passes the student's review before anything is
   handed in; a live quiz answer does not, so the 2026-08-28 draft rule does
   not stretch to it. Coast cannot enforce this; it is an instruction.
4. **A "What's wrong" block on the setup page** for a student whose agent
   has not connected, the one case no agent can help with: a fixed checklist
   from the same status data, no model, and an email-Ari link carrying a
   snapshot of the state (no tokens, no coursework).

## What is not

No chat panel, no server-side model call, no Botpress or other third-party
widget (it would hold student support chats and need the CSP loosened). No
grade prediction and no ranking: the tutor tool returns material, not advice
on what to skip.

## Open, from the Muse trial

Whether Muse answers well from read tools (never tested), whether the free
plan's reported ~75 messages a day covers tutoring plus the nightly run, and
whether Muse's self-built connector sees new tools without a rebuild.
