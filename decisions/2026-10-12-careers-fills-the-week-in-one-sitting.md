---
title: Coast Careers fills the week's applications in one sitting
date: 2026-10-12
status: accepted, ships after a live test
owner: Ari
---

Ari, 2026-10-12, approving step 4 with both recommendations
(`00-inbox/2026-10-12-careers-fills-the-week-in-one-sitting-plan.md`). It aims
at fewer hours for the same interviews, the other half of interviews per hour
(decision 2026-10-12).

**The decision.**

1. **`get_application` with `week` hands over every fillable application in
   this week's list,** up to 10. A held application is not in the week, so it
   is not handed over. Any job that cannot be filled is named, with the reason.
2. **The agent fills each in its own tab and stops before Submit.** It reports
   each with `report_fill`, then gives the student one list. The student reads
   each tab and presses Submit (decision 2026-10-01 stands).
3. **A form the agent filled, and was not stopped on, counts at the student's
   share:** 2 minutes on Greenhouse, Lever or Ashby, 8 on Workday, 5
   elsewhere. These are estimates, to be replaced by the live test's timings.
   `results` splits by filled.

**It ships after a live test:** three real Greenhouse or Ashby applications
on Claude and on ChatGPT, stopping before Submit. It records forms per run,
agent tasks used, minutes, and what stopped it. If a run fills only one form,
the sitting becomes a list of single fills.
