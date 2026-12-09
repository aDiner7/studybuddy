---
title: Coast Careers acts when an offer comes
date: 2026-10-12
status: accepted
owner: Ari
---

Ari, 2026-10-12, approving step 7 with both recommendations
(`00-inbox/2026-10-12-careers-when-an-offer-comes-plan.md`).

**The decision.**

1. **A job's first offer stages one `offer_review` item** for the student's
   own agent (migration 0112). Its brief lists the student's other live
   processes: an interview or assessment recorded, and no rejection or offer.
   It also lists the student's other offers and confirmed lines.
2. **The agent writes one document:**
   - what to check before saying yes (deadline, start date, location, pay),
     read from the offer, never guessed;
   - a draft to each live process asking it to move faster, only to someone
     the student already talks to there;
   - a negotiation email only if the student asks, citing public pay ranges
     and saying when internship pay is usually fixed.
3. **The student sends every email and alone accepts or declines.**
   `careers_expedited` records a "move faster" note the student sent.
4. **`results` counts `offers_after_expedite`:** offers that came after such a
   note.
