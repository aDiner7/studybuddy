---
title: A chapter can be shared with the class
date: 2026-10-06
status: accepted
owner: Ari
---

# A chapter can be shared with the class

## Context

Andrew Chen's "Do agents have network effects?" (read 2026-10-06): a solo
agent has none, and Claude and ChatGPT will always be the smarter agent.
What they cannot see is a course: every student in it has the same
syllabus, lectures and exams. Coast already pools the course (`courses`,
`course_materials`, `course_extracts`); everything a student's agent writes
is private. This opens one thing, the essay's content-creation loop: a
chapter's notes, shared by link, bring classmates in. Plan:
`00-inbox/2026-10-06-shared-chapter-notes-plan.md`.

## Decision

- A student shares **one notes submission** by link. A draft, a mock exam,
  flashcards (one student's review state), Careers and mail are never
  shared. A draft passed to a classmate is collusion, and locked
  decision 4 lets Coast draft only because the student rewrites it before
  handing it in. The database door `share_notes` refuses anything but
  the student's own notes, so a button shown by mistake still shares
  nothing else.
- **A snapshot, one live link a chapter.** It is a 128-bit token at
  `/n/{token}`, unlisted, `noindex`, `Cache-Control: private`, not in the
  sitemap, and not in a public gallery: the notes come from a professor's
  materials. The link can be turned off, and deleting the account takes it
  with it.
- **What the classmate sees, signed out:** the notes, under the sharer's
  first name (or "A classmate's notes" when they tick the box), and the
  quiz's questions. The answers wait for sign-up. Diagrams are left out,
  since they are drawn for the sharer alone. No AI-policy sentence: it
  governs what a student submits, and notes are not submitted.
- **The way in is the sharer's referral link** (`/r/{code}`). A sign-up
  that `set_referrer` records with the `coast_share` cookie present counts
  once on the link. Coast is free (PR 78): the referral is tracking only,
  and no payout is promised or shown.
- **The button** is "Share with class" above a chapter's notes, in its
  reader and its week's, opening `/chapter/{id}/share` through the page in
  Claude. The link is copied there, and turned off there.
- **Finn does not offer the share unasked.** That is a second slice, off by
  default, and waits on this slice's numbers.
- **Kill line:** after three weeks live, the button stays only at 1 sign-up
  or more per 20 links. `/admin` shows links, opens and sign-ups.

## Not decided here

Pooling for the engagement effect (one student's correction fixing a
deadline or a policy reading for the whole course, or a classmate's notes
handed to the next student's agent) reverses S3's private readings
(migration 0076), so it needs a decision of its own.
