---
title: Page errors go to Sentry as their class and place
date: 2026-10-07
status: accepted
owner: Ari
---

# Page errors go to Sentry as their class and place

**Decision (Ari, 2026-10-07).** A script error in a student's page,
once kept in `client_errors`, is also sent to Sentry as one event:
`Page error: <class> at <file>:<line>:<col>`, tagged with the tab, and
fingerprinted on class, file and line so repeats join one issue. Sentry's
"new issue" rule then makes the Plane card (label `sentry`) that the
`coast-sentry-fixer` routine reads, the same road server errors take.

**Why.** student A's account showed two page errors in a week on the admin
page and nothing reached Claude: page errors stayed in Coast's own table
and only server errors went to Sentry.

**The rule it widens.** 2026-09-17 kept a page error's message out of
anything sent to a third party. That holds: Sentry gets the class and the
place, never the browser's message, the student's id, the browser, or the
`/client-error` request and its headers. The event goes out only after
the row is kept, so the existing caps (five a page, thirty a student a
day) bound it. The server sends it; no Sentry script is loaded in the
page and the policy header is unchanged.

**Cost.** A deploy that moves lines in `coast.js` opens a new issue for
an old bug. Grouping on class and file alone would merge unrelated bugs.

**Not changed.** The student's feedback and the agent's limit reports
stay in Plane's Intake for Ari to triage; the fixer never reads them.
