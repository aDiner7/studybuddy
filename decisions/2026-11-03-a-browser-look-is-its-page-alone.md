---
title: A browser look is its page alone
date: 2026-11-03
status: accepted
owner: Ari
---

# A browser look is its page alone

Supersedes two sentences of [The student's agent drives the Mac through the connector](2026-11-02-the-students-agent-drives-the-mac-through-the-connector.md):
in point 4, that a browser run's scope includes "the browser's own toolbar and anything the page embeds
from elsewhere, which Coast cannot separate out"; and in point 11, that "a look of a browser window
includes its other tabs' titles; that is part of what is sent."

**Context.** Building slice 2 showed Coast can separate them: the Mac binds each look to the window's one
top-level web area (refusing a window with more than one), so it knows the page's frame. Codex (pass E)
and the automated security review both flagged that the whole-window still sent tab titles, bookmarks
and sidebars of other sites while only the page's host was checked.

**Decision.**

1. In a browser, a look's still is cropped to the page's frame and its outline starts at the page. The
   toolbar, tabs, bookmarks and sidebars are not sent. What the page itself embeds from elsewhere is
   still part of it.
2. A page whose frame cannot be read is refused, never sent whole.
3. From before its first read until after its last, the Mac watches the page and its window for a
   load, a new title, a move, a resize or a replaced element, refuses the look if it cannot register
   all of them, finds the page again to be sure it is the one watched, reads the crop and the window's
   frame in one moment and captures only at that frame, and discards the still if any of it changed or
   any signal fired. This narrows the limit in point 4 (a change that reverts before the second read can
   pass) to a change that raises none of those signals, or whose signal the browser delivers only after
   the Mac's last check: accessibility notifications come from the browser's own process, so no wait on
   the Mac's side proves they have all arrived.
4. A document app's look is still its whole window, which shows only that document.

**Cost.** In slice 3 a browser run's clicks map onto the page, so the agent cannot use the address bar
or tabs; it moves between pages by the page's own links, which also keeps it on the run's site.
