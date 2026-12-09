---
title: The ChatGPT walkthrough fixes
date: 2026-10-11
status: accepted
owner: Ari
---

# The ChatGPT walkthrough fixes

Ari walked a new student through Coast in ChatGPT twice (2026-10-10 and 11; notes in
00-inbox/2026-10-10-chatgpt-onboarding-walkthrough.md) and asked for what it found to be fixed.

- With billing off, whoami calls a waitlist account active: Coast is free, and "waitlisted" opened setup.
- The schedule is offered once in a conversation; a run that follows another in the same chat ends
  with its report alone (it was asked in every reply, four in a row).
- When Coast refuses an item, the agent corrects its answer if the reason says how, and otherwise
  goes on: one refused syllabus had ended a whole run.
- Asked to connect Gmail, Calendar and Drive, ChatGPT brings up their Connect options itself.
- Step 2 picks no chat app for a student who has not chosen (`preferences.agent_chosen_at`,
  migration 0104; every existing row is set, so no one set up is asked again).
- Step 2's numbering runs on past 4; the setup Copy button copies inside the click, so it works
  in the page inside ChatGPT, where the clipboard API is refused.
- The page in ChatGPT draws Today again as a run it is watching moves on.

Not done: ChatGPT's summary under-reports what it wrote (12 notes, told as 4); the nine items
parked in run 1; the home hero's blank first second.
