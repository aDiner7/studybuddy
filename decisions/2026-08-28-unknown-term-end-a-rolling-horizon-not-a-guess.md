---
title: "Unknown term end: a rolling horizon, not a guess"
date: 2026-08-28
status: accepted
owner: Ari
---


**Decision:** when `term_start` is known and `term_end` is not, `class_events()`
schedules to `max(today, term_start) + PROVISIONAL_WEEKS` (12) and the daily
launchd job extends the window on every run. Sync is idempotent, so extending
costs nothing.

**Why not the alternatives:**
- *Emit nothing* — the previous behaviour. Correct but useless: JTH-1022 would
  never reach the calendar, because Ari does not know the end date and Canvas has
  nothing to infer it from (null course dates, null term dates, zero calendar
  events).
- *Invent a December end* — asserts ~40 classes that may not happen. Exactly the
  failure this project keeps refusing.

A horizon asserts only what is near-term and lets time supply the rest.

**Every provisional event says so in its description**, including that holiday
gaps are unknown. That is the honest limit: **chagim will produce phantom 9am
blocks** until real class dates arrive. PHY-1021 avoided this by listing all 28
dates; JTH-1022 has no such list.

**A known `term_end` is never overridden**, and the description carries no
provisional note in that case. Pinned by tests.

**Live result:** 1 inserted, 28 updated. Next week now reads:

    Mon 08-31  09:00 JTH-1022   16:30 PHY-1021
    Tue 09-01  09:00 JTH-1022
    Wed 09-02  09:00 JTH-1022   16:30 PHY-1021
    Thu 09-03  09:00 JTH-1022

**Note on the source:** JTH-1022's meeting times came from Ari directly, not a
syllabus. `extracted_by` records that, and `source_file` is null rather than
claiming a document that does not exist.
