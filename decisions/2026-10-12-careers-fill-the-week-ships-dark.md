---
title: Coast Careers' fill-the-week ships dark, for admins, until the live test
date: 2026-10-12
status: accepted
owner: Ari
---

Ari, 2026-10-12, approving step 11 with both recommendations
(`00-inbox/2026-10-12-careers-207-test-made-quick-plan.md`). It amends
"Coast Careers fills the week's applications in one sitting" (same date),
which said the change ships only after a live test.

**Why.** The live test runs on claude.ai and ChatGPT against production, and
there is no staging app. So the week flow had to reach production before it
could be tested, and could not reach it until it was. Four Careers PRs waited
behind it.

**The decision.**

1. **`get_application` with `week` answers only for an admin**
   (`COAST_ADMIN_EMAILS`). Anyone else gets the one-job list, as with no
   lead, and their week is not read. The tool's description no longer names
   `week`. The rest of the change (the minutes and the `filled` split in
   results) ships to everyone.
2. **The agent rehearses the test first,** locally, with a fake test student:
   it fills three real Greenhouse or Ashby forms and stops before Submit. It
   skips any form that needs a login, has a CAPTCHA, or saves a draft as you
   type. Nothing is submitted, and no account is made.
3. **Ari runs the live test** through his admin account, from a checklist the
   rehearsal writes. Opening it to everyone is its own one-line PR, once his
   results are in.

**Not changed.** The student presses Submit (decision 2026-10-01).
