---
title: Muse is retired; the agents are Claude and ChatGPT
date: 2026-10-03
status: accepted
owner: Ari
---

# Muse is retired; the agents are Claude and ChatGPT

Supersedes [Muse is the student's agent for college](2026-09-12-muse-is-the-students-agent-for-college-and-coast-is-what-it-knows-about-school.md).

**Context.** Since the agent path went to everyone (2026-10-03), the student works in the Coast page their chat app draws: a Claude artifact or a ChatGPT widget. Muse cannot hold that page, and it took no prompt from a link, so every Muse branch was a copy-and-paste workaround. Ari, 2026-10-03: decommission it, and only have Claude and ChatGPT as the agent options.

**Decision.**
- The agent menu, Settings and every Ask or Do my work offer Claude and ChatGPT only. Claude is the default, and an unknown or stale value (Muse included) reads as Claude.
- Migration 0082 turns every saved `muse` preference into `claude`, makes Claude the column default, and narrows the check to the two.
- The `coast-muse` OAuth client (0044) is deleted with its codes and tokens, so an existing Muse connection stops working. Only Ari's account was on production.
- The marketing page names a Claude or ChatGPT account wherever it said a free Muse account, and drops the promise that no model trains on the student's work: for those accounts that is the student's own setting.

**Cost.** Muse was the free path. Claude's and ChatGPT's free plans are not confirmed to support a custom connector and the page; that is a research question, open. Ari's plan to make Coast free while the student brings a Claude or ChatGPT account is a separate decision, not taken here, and the page's $15 pricing stands until it is.
