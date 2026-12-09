---
title: "The sweep flags a stale registrar snapshot; the scheduled session re-reads Banner"
date: 2026-09-05
status: accepted
owner: Ari
---

**What happened.** On 2026-09-05 Ari swapped JUD-2640 for TAN-1051 in the
Zman term during the morning. The 14:08 full sweep reported "roster matches
Canvas" and filled the calendar from the old timetable, because Canvas had
not yet been told by Banner and Canvas is the only enrolment source the
sweep consults. Banner had the change; nothing asked it.

**Decision.** Two halves, split the way the notebook queue already is.

1. The launchd sweep gains a `registrar` stage (`scripts/registrar_check.py`)
   right after roster sync. It exits 10, with a NOTE in the log, when
   `data/registrar-schedule.json` was read seven or more days ago, or when
   roster sync just reported an enrolment change on Canvas. It reads nothing
   from Banner. It cannot: the page sits behind CAS sign-on whose session
   lives in the browser, and the earlier decision that no Coast code logs in
   or stores a session stands.
2. The scheduled Claude session (`canvas-homework-draft`, STEP 0b) runs the
   same check and, on 10, re-reads both current terms through the browser
   tool, saves the page text, and runs `registrar_import.py`. It applies
   only when the report carries no meeting-time disagreement; a disagreement
   is named in the report for Ari. If the session has no browser tool, or
   Banner shows a sign-in page, it says so and moves on. It never types a
   credential.

**Two changes to the import that this needed.**

- A disagreement Ari has ruled on is remembered. `--trust-extract` writes a
  marker sentence into the extract's notes; every later read honours the
  marker without the flag. Without this, JTH-1101 would come back as
  "would update" on every unattended read and the apply would block on a
  question already answered.
- A drop is archived. A course the previous snapshot listed as Registered
  and no page now registers has its extract moved to
  `data/extracts/archived/` and its credits removed, with the same
  provenance rule as `roster.py`: a course the registrar never served is
  never touched. Before this, the import only added; the drop side waited on
  Canvas plus two sweeps, and today it was done by hand.

**Rejected.** Reading Banner from the sweep with cookies lifted from
Chrome's store. It supersedes the no-login decision, needs Keychain access
to decrypt, and works only while the CAS session is alive, so most 07:00
runs would log a login bounce. Banner's JSON endpoints already answered 503
from a script context (noted in the earlier registrar decision).

**Unverified.** Whether the Desktop scheduled task has the Chrome tool at
02:00. STEP 0b is written to degrade to a one-line report if it does not;
the first run with a stale snapshot will show which.
