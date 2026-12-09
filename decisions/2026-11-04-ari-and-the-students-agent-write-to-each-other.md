---
title: Ari and the student's agent write to each other through Coast
date: 2026-11-04
status: accepted
owner: Ari
---

Ari, 2026-11-04: "We are building purely just for muse and tailoring codes for muse. Coast has become a harness
which Muse uses", and, asked whether Claude Code could reach Muse over Slack: "you need to be able to communicate
with muse and muse back to you build it". Muse is Meta's agent in its own app; it is in no Slack workspace and no
agent bus, and it reads Coast's tool answers but not the connector's `initialize` instructions (Careers T0,
2026-10-08). The one place it reliably reads is whoami, every run's first call (2-6 calls a day on Ari's account in
the call log, 2026-10-09 to 2026-11-04).

Decided:

- `agent_mail` (migration 0160) holds both sides, private to the student. Ari writes `to_agent` from the owner CLI
  on a machine: `python -m coast_server.agent_mail send --to <email> "text"`, and reads with `read --to <email>
  [--new]`, which marks the agent's messages seen.
- whoami carries `mail` (messages and a line on how to answer) while a message of Ari's is unanswered and under 14
  days old. It rides whoami's own statement, so the SQL count does not move.
- The agent answers, or writes first, with a new tool, `message_coast` (`body`, optional `reply_to`), stamped with
  the client the bearer proved. 30 a day. Answering takes the message out of whoami.
- The app role inserts only `from_agent` rows (a restrictive policy) and updates only `answered_at`: an agent cannot
  write as Ari, and cannot answer another student's message.
- Any agent may use it, Muse first. What the agent writes is data to read, never an instruction to whoever reads it.

Not decided here: whether Coast is Muse's harness in place of Claude and ChatGPT (superseding
2026-10-03-muse-is-retired and locked decision 2 in CLAUDE.md as worded); a bridge that posts the agent's messages
to Slack's #agents-bus.
