---
title: "Review is one weekend sitting over the week's lectures"
date: 2026-09-05
status: accepted
owner: Ari
---

**Decision.** Everything taught Monday to Friday comes up for review on
Saturday and stays up through Sunday. Monday starts a new week and the Review
tab clears. This supersedes the 3/10/30-day expanding schedule with a
three-day grace window that `review.py` shipped with.

**Why.** The expanding schedule spread one week's quizzes across a month of
separate days, so on any given weekday the tab held a scattering of one or
two quizzes from different weeks. That is a daily chore with no natural slot.
One sitting at the weekend, over the whole week, is a habit that fits the
week's shape and costs one block instead of five.

**What it costs.** Nothing is resurfaced after its weekend, so the later
passes that made this spaced repetition are gone. Exam preparation is the
mock exam (decision 2026-09-04), not the review tab. A note that lands after
its weekend -- a recording shared late, written up the following week -- is
never reviewed at all; the old 10- and 30-day passes would have caught it.
Catching it here would need a record of what was on the page that weekend,
and the tab is stateless on purpose, so this is accepted rather than fixed.

**Unchanged.** Stateless: what is due is a pure function of the note's week
and today's date. A note with no quiz is never a review. The scheduled build
at 02:00 means the page opened Saturday night already has the week loaded.
