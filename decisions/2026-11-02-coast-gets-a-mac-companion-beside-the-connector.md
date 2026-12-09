---
title: Coast gets a Mac companion beside the connector
date: 2026-11-02
status: accepted
owner: Ari
---

# Coast gets a Mac companion beside the connector

Supersedes one clause of [Coast is hosted and the student keeps only the connector](2026-09-07-coast-is-hosted-and-the-student-keeps-only-the-connector.md):
a student may now also keep a native Mac app. The rest stands: Coast is hosted, the server holds the
student's data, and no data store moves onto the Mac. The local build stays retired.

**Context.** Ari asked for Coast to be an AI-native app that lives in the Mac's menu bar or sidebar,
sees the screen, teaches what is on it and helps on outside sites. Of 19 connected students, 7 went
quiet within two days of connecting (2026-11-02). An always-present app may help; that is a bet.

**Decision.**

1. The Mac app sits beside the connector. Neither replaces the other. It is to become Coast's main
   frontend (Ari, same day), so the dashboard's pages and monitoring move into it, tracked in
   `tasks/2026-11-02-mac-frontend-parity.md`. The web pages stay until that parity is signed off.
2. It signs in with the connector's OAuth as a public client on a loopback redirect. No new auth.
3. The first slice is one thing: hold a key, and Coast explains the screen aloud and points at it.
4. Coast pays for this model call, unlike the connector, where the student's own agent pays. So the
   route is off unless `COMPANION_ENABLED=1`, and each student has a daily limit. Pricing waits until
   there is use to price.
5. Screenshots are not stored or logged. They go to the model and are dropped.
6. Coast does not answer a live quiz or exam on screen. It offers to explain the idea instead. This
   does not bring back the AI-policy reading of 2026-10-13: Coast still reads no course policy.
7. Careers' rule stands: the agent never presses Submit or Send.
8. The panel is Apple's Liquid Glass on macOS 26 and the system material before it, always dark: a
   handle on the screen edge melts into a rail and two panes with the screen showing through the gap.

9. The whole dashboard runs in the app's window as Coast's own pages, on one renewable 12-hour session the
   Mac token exchanges for, which sign-out ends on the server, so the fixed client's grant now reaches the whole account. The consent page says so.
   The gate lets a window through by a second cookie keyed to the server's secret; a browser cannot make it.

**Not in this slice.** Voice input, controlling the screen, Windows and iPhone.

**Cost.** One more client to build and sign, Mac only, and a screen recording permission. Each
explanation costs Coast about $0.02 on Claude Opus 5.5 (2,200 tokens in, 300 out), an estimate until
the first real call.
