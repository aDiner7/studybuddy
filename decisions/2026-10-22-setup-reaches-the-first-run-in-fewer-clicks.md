---
title: Setup reaches the first run in fewer clicks
date: 2026-10-22
status: proposed
owner: Ari
---

Tracker G1, "Onboarding is too many clicks". Target: sign-up to the first artifact in ten clicks or fewer and
three inputs or fewer. Proposed on branch `feat/onboarding-fewer-clicks`; it waits for Ari's yes.

Amends, and names what it amends:
- [Setup is one step per page](2026-09-28-setup-is-one-step-per-page.md): the order is Canvas, the questions,
  the agent. The calendar is no longer a setup gate (that decision's "the setup gate still requires a feed"):
  it is the one tap on Today that `docs/hosted-behavior.md` §3 already describes. A feed address made from the
  wizard is still shown once on its own page. One step per page stands: the steps are not collapsed into one.
- [Setup introduces Finn](2026-10-01-setup-introduces-finn-and-the-goal-is-not-asked.md): Meet Finn asks the
  study time and the classes only, defaults set (Evenings, every class). The agent's name moves to Settings.
- [Free access needs an Instagram follow](2026-10-03-free-access-needs-an-instagram-follow.md): the handle is no
  longer required on Meet Finn; it is asked after the first run (a fold on the first-run step, Settings, and the
  agent through whoami). The gate itself is unchanged: it acts at Ari's upload.
- [A Chrome extension reads Canvas](2026-10-12-a-chrome-extension-reads-canvas-where-tokens-are-forbidden.md):
  with the Web Store listing live, the extension is first only in a browser that says Chrome (Ari, 2026-10-13,
  had made it first for everyone); every other browser is token-first. That decision says the token stays the way
  in wherever a school allows one: making the extension first anywhere is Ari's call, not settled by this entry.

New: the token button opens `/profile/settings#access_tokens` on the student's own Canvas, the school found from
their account or their email's domain (`universities.email_domains`). Claude's step uses Claude's install link,
name and address prefilled (claude.com/docs/connectors/building/directory-vs-custom); ChatGPT has no such link
(help.openai.com 12584461), so its button copies the address as it opens Plugins. The night's hour is set once
from the study time when Meet Finn is first answered (Mornings 01:00, Afternoons 02:00, Evenings 03:00; the agent
an hour later). `onboarding_events` (0135) keeps each step's first and latest time and a count, to measure it.

Cost: a student can reach the first run without following; until Ari's next upload they are not warned. A Claude
routine is still made by hand: Coast cannot create one.
