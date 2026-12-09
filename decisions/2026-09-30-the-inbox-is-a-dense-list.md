---
title: The Inbox is a dense list
date: 2026-09-30
status: accepted
owner: Ari
---

# The Inbox is a dense list

Supersedes [The Inbox is soft sheets](2026-09-29-the-inbox-is-soft-sheets.md) for the Inbox, and the layout of [One Inbox](2026-09-30-one-inbox.md). What One Inbox decided about sources, Done and the count still holds.

**Context.** The one-list Inbox wasted space. The sheet was capped at 52rem, so a laptop's right third sat empty. Each line took about 90px, with the buttons on a row of their own.

**Decision.** Ari approved the mockup on 2026-09-30.

- **Full width, no sheet.** The heading is "Inbox" with its count, which is the rail's number.
- **One line per item on a laptop.** Each row has the source's icon; where it is from in words (Coast, Canvas or Email) over who; the subject and its line, cut to one line; the time; then the buttons, with Done in solid ink. Coast's own messages wrap, since they have no link to read the rest. On a phone a row stacks to about three short lines, with the buttons under it.
- **Coast's warnings are a strip on top**, each reading "From Coast", with its fix link and Done.
- **Today, Yesterday and Earlier** group the rest, newest first. Today and Yesterday show the time, and Earlier shows the date.
- **All, Coast, Canvas and Email tabs** have their counts. They are radio buttons the stylesheet reads, so they work without script, and Done counts down the tab and the heading in place.

**Out.** No "Done all", and no search.
