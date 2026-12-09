---
title: The morning classes count on the GPA one by one, at Banner's hours
date: 2026-09-05
status: accepted
owner: Ari
---

**Supersedes** the 2026-09-03 note in `data/course-credits.json` that the
morning session is one GPA unit of 2.5 credits graded as the mean of its
classes, and the part of
[per-user data is untracked](2026-09-03-per-user-data-is-untracked-and-onboarding-is-a-session.md)
that had the registrar importer write that unit.

**What InsideTrack says.** Banner's View Registration Information for Zman
Stav (Fall) 2026 lists the three morning classes separately, each Standard
Letter, each at its own hours: Parshat HaShavua 2.5, Prayer Seminar 5,
Survey of Jewish Thought 7.5, fifteen of the term's hours, at the
Undergraduate Torah Studies level. View Grades shows every past zman the
same way: one row, one letter, its own GPA hours and quality points per
class. There is no morning unit anywhere on the record.

**Decision.** Each morning class counts on the GPA at the hours Banner
gives it, with its own letter. The target GPA is the COMBINED average over
both levels, Torah Studies and college, which is also how the prior record
in `data/gpa.json` was read (184.833 quality points over 60 hours).

**What changed.** `groups.morning` stays in the credits file, but only as
the calendar track: `regen_zman_dates.py` reads its `courses` to know which
classes follow the zman dates. It no longer carries `credits` or `grade`,
and `fold_groups()` folds only a group that has a `grade` rule. The
registrar importer writes membership and never a grade rule; one a student
added by hand is left alone. The GPA card gains three rows at 2.5, 5 and
7.5 credits and loses the "Morning session" unit row.

**Cost.** The morning classes were weighted at 2.5 credits against
Banner's 15, so every projected figure on the card, the term GPA, the
cumulative, and the term GPA needed for the target, was wrong whenever the
morning grades differed from the afternoon ones. A student whose school
really does grade a morning session as one unit adds `credits` and
`grade: mean` back to the group by hand.
