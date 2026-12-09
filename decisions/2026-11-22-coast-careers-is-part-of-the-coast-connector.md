---
title: Coast Careers is part of the Coast connector
date: 2026-11-22
status: accepted
owner: Ari
---

# Coast Careers is part of the Coast connector

Ari, 2026-11-22, on seeing claude.ai's connector menu list "Coast" and "Coast Careers" side by side: "fold them into
one." Two toggles for one product confuse a student, and the three chats are equal now
(2026-11-22-coast-runs-in-muse-chatgpt-and-claude-with-no-dashboard), so nothing is gained by a second connector.

Supersedes the "its own connector" clause of
2026-10-08-coast-careers-is-its-own-connector-for-students-with-no-dashboard (the rest of it stands: students first,
no dashboard, the agent is the whole interface, contacts by archetype, the student sends and submits). Supersedes the
"the fixed coast-muse client stays Careers-only" clause of 2026-11-03-muse-may-do-school-work-through-the-connector.
Amends the task text of 2026-11-09-careers-offers-a-weekday-morning-check.

## What is decided

1. **One connector.** `/mcp` serves the school tools and every one of Coast Careers' own tools (`careers_*`,
   `submit_people`, `submit_funded` and the rest), names unchanged, to every student whatever Careers' switch says:
   Muse turns Careers on at `whoami`, after the client has fetched the tool list. The nine names both connectors
   served were always the school's own tools mounted on Careers, so nothing is renamed.
2. **Careers' rules stay in `careers_whoami`.** For a student with Careers on, `whoami`'s instructions and its
   `careers.next` (every client, since Claude and ChatGPT read initialize only at connect) say to call
   `careers_whoami` for internships and jobs. On `/mcp` `queue` is the school's, which a night run follows to
   `report_run`; Careers' continuation is `careers_queue`, in every Careers answer there (its own tools,
   `submit_job_fit`, `submit_posting`, and `submit_draft` on a Careers item), as `queue_rule` says. `list_work` with
   a Careers kind is a Careers call: refused by the invite gate when it is on, not held by the school's first batch
   or setup, and not crowded out of ChatGPT's share by school items.
3. **Nothing else moves.** The same scopes gate each tool (`careers`, `careers.fill`); the invite gate, when on,
   refuses Careers' tools and leaves school ones; Careers' own calls stay out of `agent_calls`, so the school's
   "last called Coast" reads do not move.
4. **The old `/careers/mcp` keeps working until 22 December 2026**, then is retired on its own train. Until then its
   `careers_whoami` carries `move`: tell the student once to add Coast at `/mcp` if they have not, then remove "Coast Careers", and
   change a scheduled weekday check to the new text. Coast cannot remove a connector from a student's chat, and
   serving the merged list there too would show every tool twice to a student with both.
5. **The weekday check's task text** names "the Coast connector". A student whose check is already seen running is
   not offered it again; one who has the old text is told by `move` to change it.
6. **The fixed `coast-muse` client** is served on `/mcp`. It still counts as no chat the student picked.
7. **A Careers-only student (no Canvas)** on `/mcp` is asked for Canvas by `whoami` as any student is; Careers'
   tools work for them without it. **Such an account (one that has had Careers, with no Canvas) is free
   indefinitely for Careers work**: it opens no free week, whatever its Careers switch says now, and its Careers
   drafting is never refused for one, as on `/careers/mcp`, which never opened one; school drafting waits for Canvas. Ari, 2026-11-22, asked how
   the train 99 review's finding should be fixed (a Careers-only student's first `/mcp` call started the week and
   locked them out on day 8): "its free indefinetly". Linking Canvas makes it a school account, and the week opens
   at the agent's next call as it does today.

## Cost

About 55 tools and 54 KB of descriptions on every student's connector, against 30 and 31 KB before. Measured
`get_application week` on `/mcp` runs 27 statements, 2 more than on `/careers/mcp`, because the school path logs
the call; the ceiling in `tests/server/test_perf.py` says so.

## Not decided

How many students have `/careers/mcp` installed (tokens are not bound to a resource, so the server cannot count
them), and whether the 22 December retirement moves.
