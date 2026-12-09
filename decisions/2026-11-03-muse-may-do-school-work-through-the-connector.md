---
title: Muse may do school work through the connector
date: 2026-11-03
status: accepted
owner: Ari
---

# Muse may do school work through the connector

Supersedes, for the school connector, [Muse is retired; the agents are Claude and ChatGPT](2026-10-03-muse-is-retired.md).

**Context.** Ari, 2026-11-03: Coast should tailor itself for Muse, which runs on free credits and acts on its own. A Muse that registers its own OAuth client (every redirect on agent.meta.ai, flagged `muse` by `oauth.bearer_client`) already reaches the school `/mcp`: only the fixed `coast-muse` id is refused there. It got none of Coast's standing rules, because Muse never reads the `initialize` instructions (Careers T0, 2026-10-08). The plan is `00-inbox/2026-11-03-tailor-coast-for-muse.md`.

**Decision.**
- A self-registered Muse is a supported agent for school work through the connector: whoami, the mail step, list_work, get_item, the submit tools and report_run.
- Its whoami carries `instructions`, the same text `initialize` gives every other agent, so the rules reach it.
- The fixed `coast-muse` client stays Careers-only, refused at the school `/mcp` as before.
- Not changed here: the agent menu, Settings and every offer still name Claude and ChatGPT only; `preferences.agent` still admits only those two (migration 0082 stands); no page is drawn for Muse. Each waits on the plan's open checks: whether Muse can show a page (the 2026-10-27 spike's gate 3), whether its recurring task runs unattended, and Muse's drafts against Claude's on equal briefs.

**Cost.** The instructions Muse gets are written for Claude or ChatGPT (chosen by the student's saved app), so their dashboard steps ask Muse for things it cannot do; a Muse variant is a follow-up. Each Muse whoami grows by about 11 to 13.5 KB.
