---
title: App directory reviewers sign in with a password to a demo account
date: 2026-11-03
status: accepted
owner: Ari
---

# App directory reviewers sign in with a password to a demo account

## Context

Listing Coast in Claude's Connectors Directory and the ChatGPT app directory needs a test account
with sample data that a reviewer can sign in to (ChatGPT's asks for one without two-factor sign-in).
Coast's only sign-in was Google, and a new account has no classes until a night reads Canvas.

## Decision

- One fixed account, `reviewer@usecoast.app`, signs in at `/reviewer` with a password. Only its
  scrypt hash is kept, in the Fly secret `COAST_REVIEWER_PASSWORD_HASH`. With the secret unset,
  `/reviewer` is 404 and a signed-out connect goes straight to Google as before.
- With the secret set, a signed-out connect shows a chooser: Continue with Google, or the reviewer
  account. Either comes back to the connect question.
- The form carries a token tied to a cookie only `/reviewer` sets, so a page elsewhere that knows
  the password cannot sign a student's browser in to the shared account (login CSRF).
- Ten checked tries in fifteen minutes shut the door for the rest of the window, counted per
  machine, and at most two password checks run at once (each is a 16 MiB scrypt); a try turned
  away as busy is not counted. Someone who keeps failing can hold the door shut; for a
  reviewer-only account that is accepted (counting per client would trust a forwarded address,
  and a shut door costs a reviewer a retry, not a student anything).
- The account is at its own demo school (`coast-demo`) with four generic classes (Intro to Biology,
  Microeconomics, Writing 101, US History), this week's deadlines, staged work and three cards, so
  no sample course sits beside a real school's. Its goal starts at maintain.
- Its Canvas is linked by id with no token, so no night and no Run now ever runs for it: nothing
  reads Canvas or calls a paid model on its behalf.
- Ari refreshes it by hand right before each submission (`python -m coast_server.demo` on Fly),
  which first signs out every browser and agent connected to it, then replaces the work,
  deadlines and cards. No scheduled job.
- Each submission gets a new password: a new hash, then the re-seed. Signing out ends existing
  access; only the new password keeps an earlier directory's reviewer from signing in again.
- The password is random and at least 24 characters (`--hash` refuses a shorter one): the brake
  counts per machine, so length is what makes guessing hopeless.
- It is never an admin and never has Careers.
- The onboarding sandbox seeds its fake night with the same function, keeping its own classes.

## Not in this decision

Tool labels on the Careers connector, a docs page, and an under-13 line in the privacy policy.
