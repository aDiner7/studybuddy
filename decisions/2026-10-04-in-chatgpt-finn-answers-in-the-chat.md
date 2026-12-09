---
title: In ChatGPT, Finn answers in the chat, and a chat app's side panel gets the rail
date: 2026-10-04
status: accepted
owner: Ari
---

# In ChatGPT, Finn answers in the chat, and a chat app's side panel gets the rail

**Context.** Ari connected Coast in the ChatGPT desktop app (2026-10-04) and found two things: the page beside the chat looked wrong, and Ask Finn sent the question into the chat instead of answering in Coast, as it does in Claude.

**Finn.** Claude's page answers through `sample`. ChatGPT gives an app's page no model: the Apps SDK lists `callTool`, `sendFollowUpMessage`, `setWidgetState`, `requestModal`, file and checkout calls, and no completion or sampling call (developers.openai.com/apps-sdk/build/chatgpt-ui, read 2026-10-04); MCP sampling is a requested, unshipped feature there (OpenAI community thread, December 2025). The only way to answer inside Coast in ChatGPT would be Coast's own server answering on Coast's key, paid per question. Ari declined that and kept the answer in the chat. The window now says so before the ask ("Ask Finn: the answer comes in the chat") and closes itself 1.5 s after the send, unless the student is typing again, so the answer is in sight.

**Layout.** ChatGPT's standard panel is about 850 px wide. Under 900 px Coast wore the phone's nav: the floating icon bar over the content, the three-line menu, and Today's heading in a half-width cell of its own. The phone's nav now applies under 700 px only (upright, as before); from 700 px the 80 px rail serves, and the content keeps its single-column rules until 900 px. A third card on Today spans its row instead of sitting at half width. The expanded panel (1100 px and up) and phones are unchanged. A tablet held upright (768 to 834 px) changes with it: the rail, not the phone's bar.

**If ChatGPT ships a model for the page.** Answer in place as in Claude, behind a check that the call exists; until then nothing probes for it.
