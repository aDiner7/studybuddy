---
title: The connector is pasted by hand until Anthropic lists Coast in its directory
date: 2026-09-14
status: accepted
owner: Ari
---

Ari, 2026-09-14, after the setup page's Canvas and agent steps were
rewritten and the agent step became a menu (Muse, Claude, ChatGPT).

**The question.** Why does the student have to open their agent's
settings and paste Coast's address at all? Could a pasted prompt do it,
or one Connect button on our page?

**The facts.** Muse builds its own connectors from a description, so
one pasted prompt does the whole thing there. Claude and ChatGPT do
not: a chat message cannot change either product's connector settings,
there is no API and no install link that adds a connector on a
student's behalf, and Coast holds no login to either account, by
design. The handshake runs from the agent to Coast (the agent asks,
Coast asks the student to approve), never from Coast into the agent.
The closest either product offers is a link that opens Claude's
add-custom-connector dialog with the fields empty; ChatGPT has no
deep link.

The one route to a true one-press Connect is a listing in Anthropic's
own connector directory: the student finds Coast in the list, presses
Connect, approves on our page, and never sees a URL. OpenAI's apps
directory has the same shape for ChatGPT.

**The decision.**

1. Coast aims for an official Anthropic connector listing. Finding the
   current submission process, and whether the trial-sized product
   qualifies, is a research-session task with the live web; nothing in
   the connector's code changes for it. The listing goes on the launch
   to-do as a non-blocking item.
2. Until the listing exists, the setup page stays as built on this
   date: a menu of the three agents saved as the dashboard's agent
   preference; Muse marked free with one button that copies the whole
   prompt; Claude with a button that opens the add-custom-connector
   dialog and three numbered presses; ChatGPT with the Developer-mode
   switch and Create. The copy says the student is not building
   anything, only giving their agent Coast's address.
3. Nothing is added to Coast to make this shorter: no downloadable
   Claude Desktop config, no browser extension, no automation that
   holds an agent login.

**What this does not change.** The Muse decision of 2026-09-12 (Muse is
the default agent) and the hosted decision of 2026-09-07 (the student
keeps only the connector) both stand. The connector's OAuth flow is the
same one a directory listing would use.
