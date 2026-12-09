---
title: Today in Claude sits on glass over the coast, and the Swift app is shelved
date: 2026-11-04
status: accepted
owner: Ari
---

Ari, 2026-11-04: "put the Swift front end on the shelf for now. And go back to the HTML artifact." He had four
renderings of one coastline made (morning, afternoon, sunset, night) and asked for a liquid-glass dashboard over them,
taking the Swift app's glass as the model. Of four mock-ups (rail and Today, islands, horizon, phone; canvas
https://claude.ai/artifact/WDfcECZNLcbgV9KS2jhUfq) he picked the islands, "but put the blocks in the center".

What it decides:

- **Coast for Mac is shelved.** Its code stays in `apps/mac` and its decisions stand, but no new work goes into it
  until this is reopened. The front end that gets the work is the page in the student's own Claude.
- **Only the page in Claude changes.** `claude-dashboard.html` sets `data-glass` and `data-sky` on the root; every new
  rule in `coast.css` starts `html[data-sky`, so usecoast.app, ChatGPT's page and the Mac panel look as they did
  (`tests/server/test_glass_today.py` pins it). It supersedes, inside Claude only, the site's "the page is `ground`
  and nothing else" rule.
- **The viewer's clock picks the sky** (Ari's answer, over the campus clock): 05 to 11 morning, 11 to 17 afternoon,
  17 to 20 sunset, 20 to 05 night, looked at again on every page drawn and when the tab comes back. The page asks `coast_read "backdrop"` for that
  one picture (1440 wide, about 200 KB as a data URI) and keeps it in the browser: it is a picture, nothing of the
  student's. The four never ride in one answer.
- **Always dark** (Ari's answer): the glass is the Swift panel's (`Panel.swift` glassPiece): black under a 30 px blur
  at .42 (.46 at noon, .40 at sunset, .30 at night), a lit top edge, 28 px corners. It is a web approximation of
  Apple's Liquid Glass, and a system asking for reduced transparency gets solid sheets.
- **The rail is a pill at the top, the page centred under it** on a laptop: Today, Assignments, Inbox, Classes (the
  classes drop down from it, as on a phone), Ask, and the three lines for Feedback, Earn, Tips and Settings. A phone
  keeps its bottom bar, in glass.
- **Run Finn now is a button in the pill** (Ari, while it was built: "run finn now doesnt need all this real
  estate, it can be a button at the top by the nav bar"): the page moves the button and its line into the pill, before
  Ask, and hides the Finn card, so the two cards left share the top row. The card's other lines (items waiting, the
  connect and overnight asks) are not shown on glass.
- **A page Claude already published keeps its old look** until Claude publishes the page again: the shell is
  published as given, and only the stylesheet comes fresh.
