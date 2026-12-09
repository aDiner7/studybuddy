---
title: "The agent path is an opt-in switch per student; everyone else is served as before"
date: 2026-10-02
status: accepted
owner: Ari
---

# The agent path is an opt-in switch per student

Ari, 2026-10-02 evening: "I want to ship it so that we can test whether this
works. But I told you in an earlier session, do not change the way we
currently do things. Remove it, separate it so that we can test this and keep
what's already working separate." Then, on the separation plan put to him:
"approved, build the separation plan". Builds on
[The connector path is a test; the server's own way stays](2026-10-02-the-connector-path-is-a-test.md),
and makes the rule that decision left open: which sorter wins.

**Decision.**

- **One switch per student, `preferences.agent_path`, off by default**
  (migration 0077). An admin turns it on or off from the account's page
  (Test, "Put on the agent path"), with the usual confirm page and a line in
  the action log (`path_on`, `path_off`). Nothing else turns it on.
- **Off the path, nothing changes.** Coast sorts the job leads (Jev, or Haiku),
  reads every syllabus on its own key, stages no `syllabus` item, and a
  homework brief carries the policy it was staged with.
- **On the path, the student's own agent does both, and Coast's models skip
  that student.** The server's sorter (`careers.score_new`, on arrival and at
  night) sorts nothing for them; the agent is told to sort
  (`mcp.SORT_STEP`) and gets `leads_to_sort` / `sort_leads` behind the doors,
  restored from 916504c. Their syllabus is found with no model
  (`extraction.find_syllabus`, `keep_material`) and staged for their agent
  before the homework; `get_item` gives their homework brief the reading in
  force when it is opened; Settings says the agent reads a waiting syllabus
  on its next run.
- **Which sorter wins is the switch.** Only one sorter is ever asked about a
  student's leads. Both stamp the same `Profile.version()`, because both
  answer the same three questions in the same shape: turning the switch
  either way re-sorts nothing, and the page and the alerts read either sort
  the same.
- **Nothing is deleted.** The server's model calls and both keys stay. The
  parked branch `feat/no-model-on-server` stays parked; its additive parts
  are reused here and its deletions are not.
- **The privacy policy names the exception**: an account on the test has its
  syllabi read and leads sorted by its own agent, and no model of Coast's is
  sent them.

**What it costs.** One query more in the connector's `initialize` (the switch
is read beside Careers) and none in `get_item`, whose claiming statement reads
the switch and the reading. A pooled syllabus reading is still made for an
on-path student's section when another student in it is read by the server.
