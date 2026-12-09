---
title: Coast mints no relay URLs; a deadline the night would miss reaches the student in the day, if the count says so
date: 2026-10-17
status: accepted
owner: Ari
---

Ari, 2026-10-17, after asking whether Coast should centralize an MCP webhook relay,
with the connector minting relay URLs, the way he read reason-network
(github.com/reason-machines/reason-network). The research, with sources, is
`research/reason-network-relay.md` in the project's shared files.

**Context.** reason-network has no webhook relay. It is a peer-to-peer message bus
between coding-agent daemons on developers' machines (iroh over QUIC, a signed roster,
store-and-forward mailboxes), and its "relay" is iroh's ciphertext fallback when two
machines cannot hole-punch. Its P2P suits peers that run a daemon. Coast's peers are
claude.ai and ChatGPT agents that run none, and Coast is already the centralized hub
every agent pulls from (`mcp.py`: stateless JSON over streamable HTTP).

Nothing would send to a minted URL. Canvas Live Events need an institution admin
(locked decision 1 rules that out), and Gmail push needs the Google client deleted on
2026-10-01. A chat cannot be pushed into. The one push target is a Claude routine's API
trigger: 30 fires an hour per routine, 100 per account, no idempotency key, and each run
spends the student's plan. ChatGPT has none.

The gap that is real: Canvas is read in the nightly refresh, so an assignment posted in
the morning and due that night is never drafted. The student does it by hand, and those
are the hours lost. On a $20 plan, night work spends a usage window nobody else is
using. Daytime work spends the window the student is studying in (decision 2026-09-05:
a second run in a day, plus chat, hits Pro's cap on some days).

**Decision.**
1. Coast does not mint inbound relay URLs, and no connector tool mints anything.
2. Before anything is built, the late deadlines are counted:
   `python -m coast_server.late_deadlines [--since YYYY-MM-DD]`, as the owner. For each
   draftable assignment due in the window, it reports whether a Coast draft existed by the
   deadline, whether an agent run came in time but drafted nothing, or whether no agent
   run reached it before the deadline. The last group is split by whether the student
   handed it in themselves, with how long each was visible before its due time. Counts
   only: no titles, names or emails.
3. If that count is material, the worker reads Canvas in the day, and a tool answer
   carries a short due-before-tonight line when such an item is queued, so a chat the
   student already has open offers it. The agent writes it only on the student's yes. This
   needs no setup or credential, works on any plan, and folds into an existing query so the
   pinned counts in `tests/server/test_perf.py` do not rise.
4. Only if 3 leaves a measurable remainder: setup offers a Claude student a second
   schedule trigger on the same routine (16:07). `whoami` ends a run there at once when
   nothing is due before tonight, and otherwise allows one item, on Sonnet, with no mail or
   lecture step. ChatGPT students are offered it only if the count shows they miss
   deadlines too, since it costs one of their five night slots. Coast never holds a
   routine API token.

**Why.** Hours come back from less work, not earlier work. A relay moves the same work
earlier and opens a prompt-injection channel into an agent that can send Gmail. Only a
deadline the night would miss changes an outcome, and that has a countable answer.

**Cost.** Item 2 is one command. Item 3 is a daytime Canvas poll per student on Coast's
server and one field on hot routes. Item 4 is an optional setup line, a quiet check run a
day on the student's plan, and on ChatGPT three fewer items a night. Not building a relay
gives up any future inbound integration until one has a real sender.
