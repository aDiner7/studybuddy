---
title: Coast emails a student when Canvas newly marks their work missing
date: 2026-11-28
status: accepted
owner: Ari
---

Source: the early-warning proposal Ari approved on 2026-11-28 and its spec
(`00-inbox/missing-work-warning-spec.md` in Ari's checkout).

**Why.** Coast lives only in a chat now, so it speaks only when the student
opens one, and most don't: on 2026-11-28, 30 of 36 mailable students had no
run in 7 days. Of those, 17 had Canvas read in the last 36 hours, and 9 had
work Canvas marked missing that was due in the last week. Coast stored that
flag (`include[]=submission` on every assignment) and never told anyone.

**Decision.**

- Coast emails a student when Canvas **newly** marks one of their assignments
  missing. It uses Canvas's own `submission.missing` flag and skips work that
  is excused, handed in, due more than 7 days ago, in a hidden class, or read
  from Canvas more than 36 hours ago.
- At most one such email a student a day (a rolling day from the last
  attempt to send one),
  listing every newly missing item.
  An item is named in an email once, ever.
- Only work due after Coast began watching the student (`missing_watch`) is
  news, so turning this on never mails a backlog. Accepted risk: work that
  reaches Coast late (a class un-hidden, a due date moved later) can be mailed
  up to 7 days after it was due.
- It goes to every mailable student, under the same stop link as the account
  emails, and counts against the same daily Resend cap.
- The email states facts only: the item, the class, when it was due, the
  Canvas link, and one fixed line that late work is often still accepted. No
  grade, no prediction (2026-09-02 stands).

**What this changes.** `outbox.py`'s rule that Coast mails "about their own
account, never news" now has this one exception. Grade-drop and in-chat
warnings are later slices, each needing its own decision.
