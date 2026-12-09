---
title: The student's feedback is copied to Plane
date: 2026-09-28
status: accepted
owner: Ari
---

# The student's feedback is copied to Plane

**Decision (Ari, 2026-09-28).** What a student sends through "Something
off? Tell me." is copied, as written, to the Intake queue of the COAST
project in Plane, so it lands on the board where the rest of Coast's work
is triaged. Chosen over a copy that says only "feedback arrived" and keeps
the words on Coast, which would have needed a server lookup for every card.
Fider, a self-hosted voting board, was considered and left out: with four
students there is nothing to vote on, and it is one more service to run.

**What this replaces.** For feedback only, it amends the 2026-09-17 rule
that a student's word never leaves Coast. The 07:00 alert is unchanged: it
still carries counts and never a word.

**The rules.**
- The card carries the verdict, the tab, the first eight characters of the
  Coast id and the text, HTML-escaped. Never the email or the name.
- The `feedback` row is the record. The copy is sent after the response,
  with a 5 s timeout and no retry; a failure is logged with its kind or
  HTTP status, never the text or the key, and the student never sees it.
- Off until `COAST_PLANE_API_KEY`, `COAST_PLANE_WORKSPACE` and
  `COAST_PLANE_PROJECT_ID` are all set.
- The form says so beside the box, and the privacy policy names Plane.

**What it costs.** Students' words sit with a third party, Plane Software,
Inc. The trial students signed up under the old wording and are told before
the key is set. Intake was turned on for COAST on 2026-09-28; the workspace is on
a Business trial; whether Intake survives the trial is not verified.
