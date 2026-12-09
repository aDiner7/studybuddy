---
title: The Mac app onboards like HeyClicky
date: 2026-11-02
status: accepted
owner: Ari
---

# The Mac app onboards like HeyClicky

**Context.** Ari asked that the Mac app's first launch follow HeyClicky's, which this repo took apart in
`00-inbox/2026-11-02-heyclicky-teardown.md`: a spoken interview, a demo drawn from the user's own life,
and a real job already running when onboarding ends. Coast's web wizard starts with Canvas and ends on a
button. A three-question interview was built and cut the same day (Ari: "the three questions are
stupid"); what Coast takes from HeyClicky is the real job running before onboarding ends.

**Decision.**

1. **Mac app only.** The web `/onboarding` wizard is unchanged for Windows and iPhone students. The app
   reads the same account, so a student set up on the web goes straight to Today.
2. **No questions.** The app opens on Connect Canvas. Starting writes the defaults the web's questions
   page would have (goal maintain, study time evening, the night's hour from it), keeping anything the
   student already chose, so the web wizard in the window goes from Canvas straight to the agent. Settings
   changes the goal; agents learn the rest into the student's memory as they work.
3. **Canvas and the student's agent**, on the web wizard's own pages in the app's window. The window
   hands back to the panel when both are done.
4. **The first run with a tour beside it.** The panel opens the student's Claude with the run request typed
   in, then a bar at the top of the screen walks three things on the student's own screen: the left edge,
   Expand, and Control, Option and Space. The run finishing never ends the tour (Ari, 2026-11-02); the
   bar says the run finished and the tour goes on. The work opens when the tour ends, or at once on Skip.
5. **No three cards about the student's week.** Considered and dropped by Ari for the demo during the run.
6. **Finn is on the card** (Ari, 2026-11-02): the landing page's perch, splash and leap, served alone at
   `GET /finn/perch` from the same markup and `site.css`, drawn over the onboarding card's top edge in a
   see-through view that lets clicks through. It plays again at each step.

**Not in this decision.** Any interview, several named agents, and the web wizard's order.

**Cost.** Two routes (`GET` and `POST /companion/onboarding`, 5 and 7 queries) and the server polled every
4 s while onboarding runs. No new permission.
