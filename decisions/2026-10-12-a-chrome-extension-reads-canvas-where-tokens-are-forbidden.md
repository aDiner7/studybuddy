---
title: A Chrome extension reads Canvas where tokens are forbidden
date: 2026-10-12
status: accepted
owner: Ari
---

Ari, 2026-10-12: the University of Miami blocks student access tokens; "it needs to be automatic",
lecture slides and assignments matter more than the calendar feed or email, "we are not asking Miami
for the key", then "go on the extension test" and "approved, build it".

Amends locked decision 1 (a Canvas personal access token, no scraping). The token stays the way in
wherever a school allows one. Where it does not, the student installs Coast for Canvas, a Chrome
extension that once a day calls the Canvas API in the student's own browser with their own sign-in:
the same endpoints the token used, not page scraping. Coast's servers never hold a Canvas credential
for these students. It may break a school's acceptable-use policy; that risk is the student's school's
rule to weigh, and Ari accepted it.

How it runs:
- The extension posts its listing (courses, files, modules, assignments, announcements) to
  `/canvas/ext/snapshot` under a helper token issued at `/canvas/ext/connect`. Coast answers the
  lecture, syllabus and assignment-linked files of this term's classes it has not read; the extension
  posts each (`/canvas/ext/file/{id}`) and asks for a run (`/canvas/ext/run`).
- The run is the ordinary night (`run_night`) given `extension.ReplayClient`, which answers from the
  listing. No token to renew, no Google mirror; the syllabus is read on the agent path. Such a student
  is also in the nightly batch (`linked_students()`, 0110), run from their latest listing, so a file
  sent after the day's run is not left waiting on Chrome.
- A listing is never partial: a failed page, or no classes, sends nothing. A file's bytes are taken only
  for the revision the latest listing asked for.
- The account is bound to the first Canvas user id and school the extension sends; another is refused.

What the extension sends is the student's own (Ari chose this over pooling, 2026-10-12): it came from
their browser, not from Canvas, so a student could alter it. File bytes and text live in
`extension_files` (migration 0110, private; an account export carries its text, not the file bytes,
which are the student's own Canvas files and stay on Canvas), never in the pooled
`course_materials`; a course row it names is added if missing and never renamed; its syllabus is not
kept as pooled material. The cost is no reuse of one classmate's reading for another at such a school,
which is local text extraction, not model spend.

Accepted risk (Ari, 2026-10-12): the class list, too, comes from the student's browser, so a student who
altered it could name a class at their own school they are not in and be given that class's pooled course
material: slide text and the syllabus reading. That is the instructor's course content, never another
student's work or details (shared notes go by link, not by class). Closing it would mean such a student
never reads pooled material at all, at the cost of more uploads and extraction; not done.

Proved before building, 2026-10-12: in Ari's signed-in YU Canvas tab, the session alone listed 23
courses, their files and assignment prompts, and downloaded a lecture PDF whole (551,187 bytes). Not yet
proved: the extension's background worker carrying the sign-in, and any Miami account.
