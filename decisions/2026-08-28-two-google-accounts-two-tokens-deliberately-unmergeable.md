---
title: "Two Google accounts, two tokens, deliberately unmergeable"
date: 2026-08-28
status: accepted
owner: Ari
---


**Decision:** `calendar.events` for `owner@example.com` in `token.json`;
`gmail.readonly` for `owner1@mail.yu.edu` in `token-school.json`.

One token cannot span two accounts, and merging the scopes would mean the mail
grant could also write the calendar. Tests assert the scope lists are disjoint,
that the mail scope is neither `gmail.modify` nor `gmail.send`, and that the two
token paths differ — sharing `token.json` would have the second consent silently
overwrite the first and quietly break calendar writes.

`course_mail_query()` matches only YU senders in a recent window: an automated
job reading a mailbox should be narrow by construction, not by good intentions.

**A bug worth recording: `prompt=select_account` is not optional.** Twice the
consent flow authorised the *personal* Gmail while the school account was
intended, because Google silently reuses whichever account the browser is signed
into. Adding `prompt="select_account consent"` and `login_hint` fixed it. The
account-identity check in `school_mail_auth.py` is what caught it — without it we
would have built a scanner that read the wrong inbox and reported "no course
mail" forever, which is the same shape as the term-filter bug: quietly
correct-looking, actually blind.

**Also required:** enabling the Gmail API on the project (403
`accessNotConfigured` until then).
