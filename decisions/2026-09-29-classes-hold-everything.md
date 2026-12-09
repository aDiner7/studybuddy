---
title: Classes hold everything
date: 2026-09-29
status: accepted
owner: Ari
---

## Decision

Assignments, Notes and Review leave the nav. The nav is Today, then All
classes and each class, then Status, with Feedback and Settings at the
foot. A class opens one page of six tabs, in this order: Assignments,
Lecture notes, Week summaries, Flashcards, Quizzes, Mock exams. Plan:
`00-inbox/2026-09-29-classes-hold-everything-plan.md`.

- **One page, filtered by class.** The page's own class list (the rail of
  2026-09-13) goes: the nav is the class list. Picking a class in the nav
  always opens its Assignments. All classes is the same six tabs,
  unfiltered, and the only full due list, since Today shows the three
  soonest.
- **Mock exams** keeps Review's exam dates, the next exam's countdown, and
  each exam's mock paper under it.
- **The page has no name of its own.** Its title is the class picked, or
  "All classes". Each tab carries a count for the class picked, and a line
  that says where things stand.
- **On a phone** the bottom bar is Today, All, one icon per class (the
  course's dot over a short code such as "BIO"), then Status. Past five
  classes the bar scrolls sideways. From 900px to 1099px the rail shows
  the same icons; from 1100px the sidebar shows each class's name under
  "Classes".
- **Old links keep working.** `?tab=due` opens Assignments, `?tab=review`
  opens Flashcards, `?tab=classes` opens Lecture notes, and `?tab=exams`
  (new, the mock paper's Back link) opens Mock exams.

## How it works

The tab radios (`clf-*`), the class radios (`cl-all`, `cl-k`) and the
order box (`cl-sort`) sit with the page radios, before the nav. That way
one set of stylesheet rules reaches both the nav, which marks the class
picked, and every tab's rows. Each row keeps its class slot `k<k>` from
`_slots`, which is the same map the nav uses. Twelve classes carry a rule.
There is no new query.

## Supersedes

- The nav of 2026-09-14 and 2026-09-16 (five sections).
- The folders of 2026-09-17: two on Notes, three on Review, each page with
  its own class rail.
- The sidebar's "Classes opens Notes filtered" line in
  `2026-09-29-the-dashboard-takes-the-sky-blue-blend.md`.
- Review opening on Exams when an exam is within the week, since a class
  now always opens on Assignments.

## Not changed

The local build (`scripts/build_dashboard.py`); Today, Status and Settings.
Each tab's rows are the same as before.
