---
title: "The student gets the full product, installed to run on its own; recordings are the one opt-in"
date: 2026-09-07
status: accepted
owner: Ari
---

Closes the "sellable slice" question open since *Coast is sold per
semester* (2026-09-02), where the option on the table was to sell only
Canvas ingest, deadline extraction, calendar fill and the dashboard.

**Decision.** Every buyer gets the whole product, and onboarding installs
it to run unattended, the way Ari's own copy does:

- the daily sweep and the pre-class brief as launchd jobs (ONBOARD 7);
- the Claude Desktop scheduled task that writes notes, quizzes, mock
  exams and homework drafts, created in the onboarding session, once a
  day at 02:00 on Sonnet per the 2026-09-05 decision, with *Keep computer
  awake* switched on.

Lecture recordings are the one opt-in: at the end of onboarding the agent
asks whether the student records lectures, and only then does the Drive
grant, the Whisper install and the recording watcher. The phone-decision
watcher stays Ari's own convenience and is not part of onboarding.

**Why not the slice.** The site's headline sells AI leverage: notes,
quizzes, drafts. Those need no install beyond the agent the buyer already
has, so withholding them saves nothing and turns Coast into a calendar
tool. The "four launchd agents, three OAuth grants, Node and Mermaid"
picture in the launch todo overstated the footprint: two jobs and one
extra grant are the difference between the slice and the full product,
and the Node/Mermaid dependency could not be found in the setup scripts.

**Why local, not a cloud job.** Ari asked why the laptop must be awake for
a scheduled job. Because the job is not in the cloud: the Desktop task
runs in the app on the student's Mac, where the database, the Canvas
token, the Google grants and the extracts live by locked decision. A
cloud routine runs in Anthropic's sandbox and cannot see that disk; giving
it access means copying the data and the secrets out, which the site
promises never happens. A closed lid still sleeps; the run then fires on
wake and collides with the student's morning window on Pro.

**What it costs.** Onboarding grows by one step: create the task, turn on
keep-awake, ask about recordings. The support surface is the whole
product. On Pro the overnight run is once a day on Sonnet and can die on a
day of heavy chat; Ari's copy runs twice on Max. The roommate trial now
measures the real product, including whether the 02:00 run survives Pro.
