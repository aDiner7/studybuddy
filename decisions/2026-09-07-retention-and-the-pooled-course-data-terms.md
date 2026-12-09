---
title: Coursework is kept while the account is active and deleted 30 days after expiry; course data is pooled by consent in the terms
date: 2026-09-07
status: accepted
owner: Ari
---

Ari, 2026-09-07, adopting the wording proposed in `docs/hosted-prd.md`.

**Retention.** A student's private data (Canvas token, Google grants,
grades, drafts, notes, quiz answers, attendance, preferences, calendar
feed) is kept while the account is active. At expiry the account is
read-only for 30 days, then everything private is deleted: rows purged,
the Canvas token destroyed at Canvas where the API allows, Google grants
revoked, the feed secret invalidated. A student can ask for deletion at
any time from Settings and gets an export first. Coast stores transcripts,
never audio.

**Pooled course data.** The sign-up terms say that what describes a
course, not a student, is kept and shared with every student in that
section: the syllabus extract, meeting patterns, the instructor, the
material list, chapter boundaries, and aggregate drafting lessons learned
from edits, as patterns and never as a student's text. This survives the
student's deletion. A student's own coursework is private to them and
never pooled.

**The admin.** Ari can see job status, run logs and counts, and reads a
student's coursework only with consent recorded on the account.

Implements the "least data with a stated retention period" obligation of
the hosted decision.
