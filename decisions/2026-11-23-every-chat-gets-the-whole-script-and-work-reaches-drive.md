---
title: Every chat gets the whole script in whoami, and finished work reaches the student's Drive
date: 2026-11-23
status: accepted
owner: Ari
---

# Every chat gets the whole script in whoami, and finished work reaches the student's Drive

Ari, 2026-11-23: "no more dashboard. users interact over the chat and access everything through chat or google
drive." Builds on `2026-11-22-coast-runs-in-muse-chatgpt-and-claude-with-no-dashboard`.

## What was seen

Coast was walked by hand in Claude at claude.ai, on Ari's own account, as Muse had been walked before it.

- "what's due this week?" was answered in the chat from get_today.
- "show me my Coast dashboard" was not: Claude drew a grades widget of its own and sent the student to "the full
  dashboard at usecoast.app", which does not exist.
- Asked what it held, Claude said the connector's instructions end in "… [truncated]". claude.ai handed it the
  first 4,095 of 14,758 characters. Claude Code keeps about 2,000. "Coast has no page, so never build one" sat at
  character 13,500. The mail step, report_run, the overnight offer, the driver spec and the refresh line were cut
  off too.
- Muse was never affected: it does not read initialize, so since 2026-10-08 whoami has carried the whole text to it.
- A drill and its revision were filed correctly and came back as a link to `/work/{id}.pdf`, which sends a
  signed-out student to the landing page.

## Decided

1. **whoami carries the whole standing text to every chat**, not only Muse. Each chat gets its own text
   (`mcp._told`), as initialize gives it.
2. **What a chat must know before its first call sits at the start.** The no-page rule is inside the first 512
   characters, where ChatGPT weighs the text and where the overnight ask already had to be; the line saying whoami
   holds the whole text is inside the first 2,000 (`mcp.HEAD`). A test fails if either moves out.
3. **Nothing an agent reads names a dashboard** but the rule against building one.
4. **A LaTeX paper's PDF is copied to the student's Drive**, into `Coast/<term>/<course>/Mock exams`, one file an
   item, replaced in place on a revision. Supersedes "not copied" in `2026-11-17-mock-exams-are-latex`; it is
   still a PDF, never a Doc, and never read back.
5. **The copy is made at once and its link is handed back**: a mock exam handed in, a paper or drill asked for in
   the chat, and a revision (notes included, which waited for the night before) answer with `drive` beside `pdf`
   when the student's Google is connected. With no Google, or Google down, the work is kept and the answer has no
   `drive`; the night sends what a submit missed. A notes or draft submit, which already made its Doc at once
   and answered with `doc_url`, now answers with `drive` too and a line saying what it is: nothing had told the
   agent to hand that link over.
6. **The chat link stays.** Ari chose the pdf link plus the Drive copy over Drive alone, so a chat whose student
   never connected Google still has a link.
7. **The signed-in reading pages stay for now** (`/review`, `/chapter`, `/exam`, `/week`, `/work/.../edit`): Ari
   decides each later. Nothing is deleted here.

## Added the same day, after ChatGPT was walked

- ChatGPT, reconnected to the same account, still listed `show_dashboard`, gone since 2026-11-22: a reconnect
  does not refresh its copy of Coast's tools. Called, it was answered "unknown tool", and ChatGPT then gave the
  student an "Open Coast Dashboard" button to Coast's site. A call to a tool Coast dropped (`tools.GONE`) is now
  answered with what to do instead and a line asking the student to refresh the connector.
- ChatGPT would not quote the instructions it holds or say whether they are cut, so where it cuts them is unknown.
- One upload of a paper's PDF at a time, and only of the item's newest version, under a lock of its own (Codex gate
  pass 1): two at once each made a file, and an older version finishing last left the newer marked as sent.

- That lock is never waited for (Codex gate pass 2): an upload that finds the item's lock held leaves the paper to
  the night, and a Save on the site makes its copy off the server's loop.

## Open

- A paper's upload holds one database connection while Drive answers, where a Doc's does not. Fifteen slow uploads
  at once would use the pool up (Codex gate pass 2, P2); moving the upload out of the transaction is owed.
- A PDF made in Drive whose record then fails to save is made again on the next try (pass 2, P3).

- Whether ChatGPT's safety checks object to a tool answer that carries instructions is unknown until it is
  walked on this code, live.
- A Coast run, the mail step and in-chat setup were not walked in Claude: Ari's queue was empty (his Canvas token
  had lapsed) and the demo account is seeded with setup already answered.
- whoami over the connector costs two more queries for Claude and ChatGPT, the text's read in its own scope:
  `tests/server/test_perf.py` counts it over `/mcp` and its ceiling went from 16 to 18. That read was three
  statements and is one, which lowered Muse's whoami from 24 to 22.
- A revision, and a paper filed in the chat, now reach Google inside the request, and read the student's latest
  versions to find the one to copy. No query ceiling covers them yet (Codex gate pass 1, P3).
- The first night after a deploy copies every LaTeX paper kept since 2026-11-17 into each connected student's
  Drive, in one night.
- The first 4,095 characters still do not hold the mail step or report_run. A run opens with whoami, which now
  carries them; a chat ask that never calls whoami acts on the head alone.
