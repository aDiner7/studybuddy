---
title: The member card carries the student's name
date: 2026-10-03
status: accepted
owner: Ari
---

Amends "Membership is a permanent number at the first finished run"
(2026-10-03) on one point: the card at `/member/card` shows the student's
name under "#N", not the number alone (Ari, 2026-10-03).

- The name is Google's, saved at every sign-in (`auth.py`, `students.name`);
  no new scope and no new column. A student whose Google account gave no name
  gets the card without one, never their email.
- A long name wraps onto two lines and shrinks only as far as it must.
- Still never on the card: the email, and the total of members.
- The card is the student's to share or not; Coast posts nothing.
