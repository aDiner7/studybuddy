---
title: The signed-in page is the account, not the work
date: 2026-11-09
status: accepted
owner: Ari
---

# The signed-in page is the account, not the work

## Context

A student signed in at `/` in a browser, once set up, gets `connect.signed_in`: "Your Coast page lives in your AI",
an Open button, export, sign out and delete. Nothing on it says whether Coast is working for them.

`2026-11-09-muse-alone-runs-coast-and-there-is-no-dashboard` says the student meets Coast in a chat with Muse and that
"a feature that only shows on a page is not built". It retires the dashboard as the place to look at the week. It
does not say where a student sees their membership, their referral link or whether their account is healthy, and
three of those things are facts Muse cannot be trusted to report: whether Canvas is still syncing (the extension only
runs while the student's computer is on), whether Muse itself has called lately, and how much of the 7-day trial is
left (`2026-11-08-coast-is-seven-ninety-nine-a-month`). An agent that has stopped calling cannot say it has stopped.

Ari, 2026-11-09, asked for such a page, with a referral link, a tracker of the people referred, and the member number.

## Decision

1. **`/` signed in is an account page.** It shows the account and Coast's own health. It never shows coursework: no
   Today, assignments, grades, notes, drafts or plan. Those stay in Muse's chat and the student's Drive, as the
   no-dashboard decision says. This narrows that decision; it does not supersede it.
2. **The member card, at the top.** "Member #N" from `students.member_no`, the number `claim_member_no()` gives in the
   order of each student's agent's first call (`2026-10-11`, migration 0105), not the order of sign-up. With no number
   yet: "Your number comes with Muse's first call."
3. **Your link.** The student's `/r/<code>` with a Copy button, the link `2026-09-29` referrals already store
   (`students.referred_by`, migration 0054). One line under it says what it pays: a free month at a friend's first
   payment and again at their third (`2026-11-08`).
4. **People you brought.** A count of signed-up friends, then one row per friend, email masked as
   `billing.friends` already masks it, with where they stand: signed up, on trial, paying, and the free months earned
   from them. With none: "No one yet."
5. **Is Coast working.** Four rows, each a fact and its time, never a guess:
   - Canvas: when Coast last read it, by token or by Chrome. Past a day, the row says so and how to fix it.
   - Muse: when it last called Coast. Never called, or quiet past two nights, says so and links the setup step.
   - Drive: an Open Drive button to the student's Coast folder, where the no-dashboard decision puts their work.
     It shows no status (grey) until Coast knows when work last landed there.
   - Plan: trial days left and a Subscribe button, or subscribed and the next charge, or ended with Subscribe.
6. **The account rows: sign out, delete.** "Download everything Coast holds on you" leaves this page
   (Ari, 2026-11-09); the Drive row of item 5 takes its place. The `/settings/export` route itself is not removed
   here.
7. **It is drawn in the landing page's look** (the site skin), one column, readable on a phone.

## Not decided here

- Whether Muse also says these things in chat. Nothing stops it; this page is where they are true when it does not.
- Where the Drive link comes from. How work reaches the student's Drive on the Muse path is still open
  (no-dashboard decision), and Coast stores no Drive folder for a student today. Until it does, the row says the
  work is in Drive and links to drive.google.com.
- The admin, who keeps going to `/admin`.

## What it costs

One server-drawn page reading what already exists: `students.member_no`, `billing.friends`, the referral code,
`agent_calls`, the last Canvas read and the trial clock. No new table, no migration, no new tool. The risk is drift
back into a dashboard; item 1 is the line, and a coursework row on this page needs a new decision.
