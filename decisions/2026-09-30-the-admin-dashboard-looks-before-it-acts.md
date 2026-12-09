---
title: The admin dashboard looks before it acts
date: 2026-09-30
status: accepted
owner: Ari
---

# The admin dashboard looks before it acts

**Context.** Ari had two admin pages, referral payouts and the comp form; everything else about an account was a command-line tool or the 07:00 alert, which names no one because it leaves the box. On 2026-09-30 he asked for one place to manage every account, and chose the order: see first, act second.

**Decision.** Three slices; this is the first.

- **Slice 1, look only.** `/admin` shows a count strip, a revenue line, what needs attention, the funnel and a searchable list of every account; `/admin/accounts/<id>` shows one account's plan, payments, connections, counts and what happened. Nothing on either page changes an account.
- **Counts and status, never the work.** The privacy page says the operator sees whether the night ran and counts of what was staged, and reads coursework only with consent. So the pages carry no title, brief, note, draft, card or error message; a night's failure shows its step and the exception's class. What a student sent through the form, and the script errors their page reported, are shown as written, as the privacy page already says.
- **Two doors, the billing role's.** `admin_accounts` and `admin_timeline` (migration 0059) are SECURITY DEFINER functions the web role cannot execute, as `owed_referrals` is. The gate is the admin email list, checked on the server on every page.
- **Needs attention** is the alert's idea of trouble with the name attached: a Canvas token within a week of expiring, a broken Google grant, a failed or missing night, work waiting with no agent calling for a day and a half, and a trial ending within three days.
- **Revenue.** Paying is an active account whose latest payment was a real charge; a comp or a promotion's month is not. The monthly figure is paying times $15. Collected is every payment to date.
- **Plain pages.** No dashboard script and no session replay on a page of every student's email, and the pages are not cached. Search is the server's.
- **One list, a fixed number of queries**, pinned in `tests/server/test_admin.py`.

**Next.** Slice 2: the actions (comp, extend a trial, end access, sign out everywhere, delete, message a student), each confirmed and logged. Slice 3: approving a referral's free month in one press, after Codex reviews it.

**The privacy page.** The agent first told Ari that counts and status needed no change to the privacy page. That was wrong: "Who can see your data" did not say the operator sees the plan and payments, whether Canvas, Google and the agent are connected and when they last ran, the last sign-in, or who referred whom. Ari approved a sentence saying so on 2026-09-30, and it ships with this slice.
