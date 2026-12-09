---
title: "Coast is hosted; the student keeps only a Claude connector; users' data is the moat; launch in three weeks behind a waitlist"
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, 2026-09-07, after the LaTeX and code-homework work of the same day:
the two things he wants are to store users' data, which becomes the moat,
and to never ship the source, which is too risky. Neither is possible while
the program runs on the student's laptop, so Coast moves to a server.

**What this supersedes.** Locked decision 2 in CLAUDE.md (personal tool,
one student per clone, no multi-user, no auth, no web frontend) for the
hosted product; the local build stays as it is for the trial cohort and is
not developed further once the hosted core is live. The 2026-09-07
full-product-installed-locally decision, for the same reason. The site's
"never leaves the machine" promise, which must be rewritten before launch.
The 2026-08-28 "notes live in Google Docs" decision: on the hosted product
Coast is the system of record and Google is an opt-in mirror.

**The shape.** The server does everything except inference: Canvas ingest,
syllabus extraction, deadlines, calendar, the dashboard behind sign-in,
notes and drafts with PDF and Word download, and all storage in Postgres.
The AI drafting stays on the student's own Claude plan: the student adds
Coast as a remote connector, and the 02:00 scheduled task calls its tools
(next brief, lecture material, submit draft, submit notes). No source
leaves the server; the client is a URL and a sign-in; the inference bill
stays where it is today. Lecture recordings remain the one local helper.

**Google.** Sign-in with the basic profile scope, which needs no review.
Deadlines ship as a per-student calendar-feed subscription. Docs and
Calendar write-back is an opt-in "Connect Google" behind the file and
calendar-events scopes only, no Gmail; it launches unverified with the
warning screen for the cohort (100-user cap) while Google's verification
runs, and goes public when that clears. Nothing waits on Google.

**The moat, as a schema rule.** Store by course and university, not only by
student: a syllabus extracted once serves every student in the section, and
the edits one student makes teach the drafter for the next. Consent for the
pooled course data is in the sign-up terms; a student's own coursework is
private to them.

**Timeline.** Three weeks of daily sessions to a private beta, Ari first,
then the trial cohort as named test users; official launch in three weeks
behind a waitlist on the marketing site. Meanwhile the roommate and
teammates run the local build for feedback. Full plan and costs in the
session of 2026-09-07; the hosting bill is small and per-student inference
is near zero because it stays on the student's plan.

**Security obligations that come with this.** Tokens encrypted at rest with
a key outside the database; tenant isolation enforced in Postgres and
tested; least data with a stated retention period and deletion on cancel;
every prompt and syllabus treated as untrusted text; encrypted backups; a
privacy policy; someone on call for the nightly run.
