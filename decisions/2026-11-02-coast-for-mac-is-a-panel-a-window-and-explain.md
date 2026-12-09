---
title: Coast for Mac is a panel, a window and Explain
date: 2026-11-02
status: accepted
owner: Ari
---

# Coast for Mac is a panel, a window and Explain

Supersedes item 8 of [Coast gets a Mac companion beside the connector](2026-11-02-coast-gets-a-mac-companion-beside-the-connector.md)
where it makes the whole app always dark, and the part of item 9 that runs pages on the glass.

**Context.** Coast's pages ran inside the glass panel at 1000px: two navs side by side, cards on glass on
wallpaper, and text crossing whatever colours sat behind it. Ari chose from the mock-ups on the "Coast for Mac
redesign" canvas (https://claude.ai/artifact/4EpHZPLcVLYXgYwm73at2G): the panel by default, a real window when
expanded, and the Explain screen when something needs explaining.

**Decision.**

1. The panel stays, and moves to the left edge of the screen, where the window's sidebar sits: 380 wide, always dark glass, Today drawn natively from `/companion/today`.
2. Expand opens a real Mac window on the same page at once, and Collapse returns to the panel. A morph between them
   was built and Ari turned it down the same day. The window starts filling the screen, with glass on the sidebar only and the page on solid ground,
   because Apple keeps Liquid Glass on navigation and text needs a steady ground. It follows the Mac's light or dark
   setting. While it is open Coast is a normal app, in the Dock and in Command-Tab.
3. Hosted pages run only in the window. The rail's sections become its sidebar in the same order, and the page drops
   its own rail (`html[data-app=mac]`, set by the app).
4. Explain clears Coast away, puts the ring on the screen and the answer in a glass card beside it, whichever size
   Coast was at. Stop or Esc puts back what was open. The panel, the window and the held keys all start it.
5. The native app uses the Mac's fonts, SF and New York. The web keeps Inter and Source Serif 4.
6. The command bar on the canvas is not built.

**Not in this change.** Native pages inside the window (Today there is still the hosted page, soft sheets and all).
They replace hosted ones one at a time, most used first.

**Cost.** Coast for Mac now has two surfaces to keep in step, and the panel's Today repeats Today's rules in Swift.
