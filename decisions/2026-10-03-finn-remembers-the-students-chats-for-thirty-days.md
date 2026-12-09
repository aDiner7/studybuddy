---
title: Finn remembers the student's chats for thirty days
date: 2026-10-03
status: accepted
owner: Ari
---

Ari, 2026-10-03, after Finn answered "do you store our previous chat" with
no: chose a server transcript over browser-only memory or remembered facts,
then "approved" the plan.

**Decision.** Each question asked in the Ask window on the Coast page in
Claude is kept with its answer in `ask_turns` (migration 0081), private to
the student, for 30 days, pruned on each keep and for everyone at the 07:00 check. The window opens on the
last five, on any device, and sends them with the next ask; a `past_chats`
tool reads the rest of the 30 days. Kept: the question (2,000 characters at
most), the answer (8,000), the tab. Never the page text the ask carried.
Two doors, no new tool: `coast_write` `ask_turn` and `coast_read`
`ask_history`, both refused off the agent path. A refused or cancelled
answer is not kept.

**The student's control.** "Forget my chats" in Settings, Account, deletes
them all at once, on the site and on the page in Claude. Account deletion
takes them by cascade; the export includes them. The privacy page says so.

**Cost.** None on Coast's API: the answers run on the student's own Claude
through `sample`. A heavy student holds about 6 MB at the cap.

**Not covered.** ChatGPT: there the question goes into ChatGPT's own chat,
so nothing reaches Coast to keep. New question clears the window, not the
memory. The night agent does not read the chats. Codex pass owed after
2026-10-04.
