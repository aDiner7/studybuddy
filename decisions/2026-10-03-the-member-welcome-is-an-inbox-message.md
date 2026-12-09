---
title: The member welcome is an Inbox message
date: 2026-10-03
status: accepted
owner: Ari
---

Amends "Membership is a permanent number at the first finished run"
(2026-10-03) on one point: the one-time welcome is a message from Coast in
the Inbox, not a box on Today (Ari, 2026-10-03).

- `claim_member_no()` sends it in the transaction that numbers the student
  (migration 0084), so a rolled-back run sends nothing and a second run sends
  nothing more. The app role still cannot write a message; the door does.
- Done on the message is the dismissal. `preferences.member_welcomed` (0083)
  is no longer read; the `/member/welcomed` route and the Got it button are gone.
- A member numbered before 0084 who never pressed Got it gets the message once.
- A message is plain text, so it names where the card is (Settings, under
  Account) instead of linking it.
