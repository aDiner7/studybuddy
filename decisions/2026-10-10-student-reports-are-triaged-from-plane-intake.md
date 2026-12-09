---
title: Student reports are triaged from Plane's Intake, and a bug's one line goes with them
date: 2026-10-10
status: accepted
owner: Ari
---

# Student reports are triaged from Plane's Intake, and a bug's one line goes with them

**What happened (2026-10-10).** Nine reports from one ChatGPT student's agent
over 9-10 Oct, and every agent report and form word before them, reached
COAST's Plane Intake as designed and stayed there: twelve items, all still
pending, the oldest from 29 Sep. Nothing triages Intake. `coast-sentry-fixer`
(enabled, 00:00 and 12:00 UTC) reads only `sentry` cards in Todo, and the 07:00
alert carries counts with "read them: python -m coast_server.pulse", which runs
only on Fly. Ari saw the reports only by opening an admin page.

**Decision (Ari, 2026-10-10).**

1. `coast-sentry-fixer` drains Intake first on every run: it merges reports
   with one cause (same kind, tool and app, the same day) as duplicates,
   accepts the rest into Todo with the label `student-report`, and then
   treats those cards as it treats `sentry` ones: a Coast code bug is fixed on
   a branch with a pull request; a cause outside Coast (ChatGPT's safety
   checks, a student's request Coast does not cover) is commented on and
   moved to Backlog with the reason. Intake stays the gate, and the routine
   is its triager. No server change for this part.
2. A bug's one line (its `summary`, at most 200 characters, written by the
   agent about Coast) now goes in the Plane title as a limit's already does.
   Its `details` stay in Coast. This supersedes the part of the 2026-10-04
   report_bug plan that kept a bug's words out of Plane: a wordless card
   cannot be triaged by a routine that cannot read Coast's database. The risk
   accepted: an agent can put a student's words into its one line.
