---
title: A week is read in place
date: 2026-10-01
status: accepted
owner: Ari
---

# A week is read in place

Amends [The lectures of the week are one doc per course](2026-09-08-the-lectures-of-the-week-are-one-doc-per-course-that-stays-after-the-weekend.md) and [Notes and Review are folders](2026-09-17-notes-and-review-are-folders-and-new-cards-enter-twenty-a-day.md): the week's page at `/week/<code>/<monday>` and its "Read the week" link are replaced.

**Context.** A Week summaries row linked to a page of its own. That page was the only one that did not read the student's saved theme, so it wore the machine's palette, and its Back went to Today, not to the class it was opened from. A chapter's notes open in place. Ari, 2026-10-01: the week should do what the notes do.

**Decision.** The row carries the chapter reader's control ("Read the week" / "Close the week"). `/week/<code>/<monday>` returns the reader's body only, as `/chapter/<id>` does: each chapter of the week under its own heading, as its own reader shows it, diagrams fetched from `/diagram/`. Signed out is a 401, a week with no notes or a malformed date a 404. The `.md`, `.pdf` and `.docx` downloads are unchanged.

**Consequences.** There is no standalone week page; an old bookmark to one gets the bare fragment. A long week is a long scroll with Close at the top; a second Close at the foot is the fix if that turns out to matter. Shipped on an in-house review (`agent-skills:code-reviewer`, safe to ship); Codex's quota is out until 2026-10-04 and its pass is owed.
