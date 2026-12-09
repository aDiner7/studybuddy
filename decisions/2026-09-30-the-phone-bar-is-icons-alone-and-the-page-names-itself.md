---
title: The phone's bar is icons alone, and the page names itself
date: 2026-09-30
status: accepted
owner: Ari
---

## Decision

Ari, 2026-09-30: "the phone navbar is getting cluttered remove the heading
assignments next to the icon on the navbar and all the headings and ... we'll
put a heading for the phone version when you click on the icon and it opens
that page".

- On a phone no tab is named in the bar: five icons, the current one in its
  pill, the counts kept. The names stay in the markup for a screen reader.
  With no name to make room for, the bar is one row at 375 px again; with
  Upload added it had wrapped to two.
- On a phone each page says its own name at its top, in the serif at 2rem,
  as a class's page already does: Today (a line of its own, `.phh`),
  Assignments and the Inbox (the heading each kept for a screen reader, now
  shown), Earn (its own, which the no-title rule was hiding). Upload and a
  class already had theirs. Settings keeps its small label.
- A laptop is unchanged: the rail names the page, so the page does not.

## Supersedes

"The current tab named in a pill of its own" in
[The phone's bar is a floating pill](2026-09-29-the-phone-bar-is-a-floating-pill.md),
and, on a phone only,
[No title on the Inbox or Assignments](2026-09-30-no-title-on-the-inbox-or-assignments.md).
