---
title: Careers has a Connectors tab, and the agent says which of the student's accounts it can use
date: 2026-10-26
status: accepted
owner: Ari
---

Ari, 2026-10-26: "we should also have a connector page in careers so user can connect happenstance and any other
relevant acc they have". On the plan (`00-inbox/2026-10-26-careers-accounts-tab-plan.md`) he chose the name Connectors (first Connections),
the agent reporting each run, a LinkedIn row, and Claude-only buttons for now.

**The decision.**

1. **A fourth tab, Connectors** (`/careers/connectors`), beside Up next, Tracker and Info, drawn like them and in
   the page Claude draws (`inclaude.PAGES`), admin-only like the rest of Careers.
2. **One row per account Careers uses through the student's own agent:** Gmail, Happenstance, Apollo and Cosign.
   Each says what Careers uses it for and the sentence its decision requires (Apollo's business-use risk, Happenstance's
   credits, Cosign's Claude only and apply first, Gmail's which account), the same words as `careers_playbook.md`.
3. **The agent says, each run** (`careers_accounts`, right after `careers_whoami`): true or false for each of the four,
   kept in `preferences.careers_accounts`, with when and the app that said (migration 0152), as the school agent says
   its Google apps (decision 2026-10-10). Coast cannot see a chat app's connectors, so a row says only what the agent
   last said: Not checked yet, Connected or Not connected, with the date.
4. **One button: connect it in Claude.** Claude's connectors page for Gmail and Apollo (directory connectors), and the
   add-custom-connector dialog prefilled with the address for Happenstance (`https://happenstance.ai/mcp`) and Cosign
   (`https://api.cosign.co/mcp`). A row the agent said is connected has no button. ChatGPT's steps are not offered yet.
5. **LinkedIn has a row and no connector.** Coast never opens LinkedIn (decision 2026-10-01): the row shows the
   student's own export (live connections and when it was uploaded) and how to download it.

**Extends** the connector decisions (2026-10-12 Apollo, 2026-10-24 Happenstance, Cosign and asks Cosign for no
permission), Careers is Up next, Tracker and Info, and Careers in Claude matches the site. Supersedes nothing.

**What it costs.** The state is the agent's word, a run old at best: an account connected since the last run shows
Not connected until the next one. A ChatGPT student is pointed at Claude's buttons. One more tool call a run.
