---
title: Free access needs an Instagram follow, checked against Ari's follower export
date: 2026-10-03
status: accepted
owner: Ari
---

# Free access needs an Instagram follow, checked against Ari's follower export

Amends [Coast is free](2026-10-03-coast-is-free.md): free, for students who follow Coast's Instagram.

**Context.** Ari, 2026-10-03: students enter their Instagram handle; those not following lose access. Research
(`docs/follow-gate-findings.md`): no API gives a creator's follower list; Instagram's messaging API could prove a
follow, but needs Meta App Review and Business Verification (no registered business yet), and Meta's developer
policy forbids rewarding a follow through an app. So no Meta API is used: the list is Instagram's own export,
uploaded by Ari. Plan: `00-inbox/2026-10-03-follow-gate-plan.md`.

**Decision.**
- The student gives their handle on setup's Meet Finn page or in Settings (`preferences.instagram`).
- Ari uploads `followers_1.json` on `/admin/followers`; the page shows what it would do, and nothing changes until he confirms.
- Everything changes at an upload, never on a timer. Not on the list (or no handle): warned in the Inbox with a date seven
  days on, and told by their agent through whoami. Still missing at an upload after that date: the account goes
  `unfollowed`, read-only as an expired account is (no night, no agent, no writes but Settings). On the list again:
  restored at the next upload. A list under half the last one is refused as the wrong file.
- A file applied once is refused (its hash is kept), the preview shows the newest follower's date, and a
  confirm applies as of the preview's date. Only the followers file's shape is accepted, never following.json.
- Only the admin emails are exempt. Coast's handle is `COAST_INSTAGRAM`; unset, no page asks and nothing is checked.
  "Restore everyone" on /admin/followers turns the gate off: every revoked account active, every gate message gone.
- Only the gate reopens what it closed: a trigger keeps an `unfollowed` account closed against any other write, a
  Stripe renewal included (its payment is still recorded). Ari's Give time reopens it; the next upload revokes it
  again if the handle is still missing (Ari, 2026-10-03).
- Applying does only what the preview showed: a sign-up or a handle fixed in between waits for the next upload. The
  admin ticks that the file is a fresh download; the page shows the most recent follow in it, not a download date.
- TikTok is not checked: its export takes days and proves nothing more.

**Cost.** Anyone can type a real follower's handle; the list is as fresh as Ari's last upload; a revoked student's
agent is refused outright, so the Inbox, not Finn, says why. The DM-code proof waits on a registered business.
