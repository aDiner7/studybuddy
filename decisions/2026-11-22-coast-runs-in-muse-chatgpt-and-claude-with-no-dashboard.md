---
title: Coast runs in Muse, ChatGPT and Claude, in the chat, with no dashboard
date: 2026-11-22
status: accepted
owner: Ari
---

# Coast runs in Muse, ChatGPT and Claude, in the chat, with no dashboard

Ari, 2026-11-22: "lets open coast up to claude and chatgpt. but retire the dashboard ... simply just provide the mcp
server which connects an llm to canvas and we are the pipeline that ingests canvas data into the llm to produce
actionable insights and the user will interact with it over chat. so we offer muse, chat, claude."

## What Coast is

Coast is two things: the pipeline that ingests a student's Canvas (and the extraction cached on it), and the MCP
connector that hands that pipeline's output to the student's own LLM. The student uses Coast by talking to that LLM.
Coast draws no page of the student's work in any chat.

## Decided

1. **Three chats, equal.** Muse, ChatGPT and Claude are supported school agents on the same connector. Setup asks
   which one the student uses; none is the default, and the site names all three. Supersedes item 1 of
   `2026-11-08-coast-is-built-for-muse-first` (Muse first) and `2026-11-11-claude-coast-is-retired`.
2. **Nobody is told to move.** whoami's `move_to_muse` and the signed-in page's "Coast is moving to Muse" section go.
   Supersedes `2026-11-11-claude-and-chatgpt-students-are-told-to-move-to-muse`. A student's existing grants keep
   working; no data moves.
3. **No dashboard, in any chat.** Keeps `2026-11-09-muse-alone-runs-coast-and-there-is-no-dashboard` on the dashboard
   and supersedes it on Muse alone. Every agent answers "what is due" and "show me Coast" in the chat from get_today,
   as Muse already does.
4. **The dashboard is switched off now and deleted later.** Now: `show_dashboard` and ChatGPT's widget resource leave
   the connector; the page-only doors (`tools.NO_PAGE`: reads `dashboard`, `dashboard_page`, `page`, `site_assets`,
   `backdrop`, `run_kit`, `run`, `ask_history`; writes `form`, `page_error`, `ask_turn`, `artifact_link`,
   `first_run`, `nudge`, `job_fit`, `write_job`) are refused with a line saying Coast has no page and leave whoami's
   `can`; the standing instructions lose the Claude and ChatGPT page paragraphs. The tests that drove the page
   through those doors are deleted with this change, since they cannot pass; tests of behaviour that outlives the
   page are kept without it. Later, on its own train: the page code itself (`claude-dashboard.html`,
   `claude-runner.js`, `claude-ask.js`, `inclaude.py`, the door functions, glass Today) and its remaining tests.
5. **Setup is the chat's, in every chat.** whoami's `setup.next` is the in-chat setup Muse had (renamed
   `SETUP_NEXT` / `SETUP_NEXT_CANVAS`), now naming Gmail, Google Calendar and Google Drive; Claude's and ChatGPT's
   page setups are gone. The first batch of three and the hold until setup is answered (2026-11-16, 2026-11-19)
   apply to any chat on the agent path, Muse included (Ari, 2026-11-22); a chat off it gets the whole queue,
   less only ChatGPT's own share of three held at once (2026-10-10), which is a claim limit, not the batch. The
   batch is chosen from the whole queue and a `kind` filter applied after it. `/open`, the old bookmark to the
   page in Claude, sends a signed-in student to the account page.
6. **Unchanged:** the signed-in account page (minus the move section), the admin pages, Careers, the night run, the
   price (`2026-11-16-coast-is-free-and-three-friends-keep-it-free`) and every rule about what the agent may write.

## Open

- The setup hold is checked where the queue is read (list_work), not at `get_item`: an item id a chat held from
  before the hold can still be claimed. Muse has had the same gap since 2026-11-19; closing it costs a query
  on every get_item, so it waits for a case that needs it (Codex gate pass 1, P2 4).
- ChatGPT's custom MCP connectors need its developer mode on some plans; setup copy says what the student's plan
  needs, checked live before the setup page ships.
- The site copy is rewritten in its own session (2026-11-22); it supersedes the 2026-11-08 "marketing sells Muse"
  line with its own entry.
