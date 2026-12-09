---
title: ChatGPT is sent on until the queue is done, and writes a kit where a course bans AI
date: 2026-10-04
status: accepted
owner: Ari
---

# ChatGPT is sent on until the queue is done, and writes a kit where a course bans AI

Amends locked decision 4 (policy-aware homework modes) for the ChatGPT client only. Adds to [In ChatGPT, Finn answers in the chat](2026-10-04-in-chatgpt-finn-answers-in-the-chat.md).

**Context.** Ari ran Coast in ChatGPT on 2026-10-04. It wrote one ECON notes item, then two after the queue nudge (PR 106), and stopped each time with more queued: ChatGPT caps the work in one reply. It refused the FYWR personal narrative because the syllabus bans AI-written work. Ari wanted every item done and nothing blocked by a course's policy. He declined Coast writing the work on its own server with Claude ("no API calls"), and the agent declined to build a way around ChatGPT's refusal (hiding the policy, or rewording the task so the model does not see the ban).

**Sent on.** After Run Finn now on Coast's page in ChatGPT, the page reads `coast_read` `run` every 30 s: items free and held, whether the agent holds an item it took in the last 45 minutes (it is writing one), and the agent's last call to Coast (the page's own reads left out). The page's looks (`run`) and its turn to send (`nudge`) are never written to the call log, so they neither count as the agent connecting nor spend the day's log rows. Once work is left, nothing is being written, and the agent has called nothing for five minutes, the page asks Coast for the turn (`coast_write` `nudge`, one statement on `preferences.nudged_at`, migration 0092, refused within four minutes of the last, and refused unless, at that moment, no item was taken in the last 45 minutes and the agent has called nothing for five) and sends the same ask into the chat again. Progress is what is left in all, free and held. It stops when nothing is left, after two sends that left as much as before, after twelve, or after five looks that failed. One look runs at a time, and a look that returns after a stop does nothing. Only the page whose button was pressed watches. This is a guess at "between items": ChatGPT gives the page no signal that a reply has ended, so an agent silent for 45 minutes inside one item can still be sent on. Codex pass 1 (2026-10-04) shaped all of this.

**Kits where AI is banned.** For a call from ChatGPT (known by every redirect it registered being exactly chatgpt.com, which the OAuth flow proved, not by the name it registered; a redirect with a backslash, a user part or a control character is now refused at registration for every client, since it reads as one host to Coast and another to a browser), a CHECK course's homework brief says to write a writing kit instead of the assignment: what the prompt asks, angles or thesis options, an outline, the evidence to use, and questions for the student to answer from their own experience, filed as a doc whose name begins "Writing kit", with the policy sentence in notes_to_student. The policy sentence stays quoted in the brief. Claude still drafts (decision 4 unchanged for Claude). UNKNOWN (no stated policy) is drafted by either.

**Not done.** Claude is not sent on; it does not stop after a few items. The send depends on ChatGPT taking a follow-up message from the page without a fresh press: if it does not, the page says so and the student types the ask.
