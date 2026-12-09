---
title: "Coast is totally free: referrals are off for now"
date: 2026-11-21
status: accepted
owner: Ari
---

# Coast is totally free: referrals are off for now

Supersedes the 7-day week and the three-friends rule in [Coast is free: 7 days, then three friends keep it free](2026-11-16-coast-is-free-and-three-friends-keep-it-free.md), and [A friend buys a week, and the share comes at the win](2026-11-19-a-friend-buys-a-week.md), while `COAST_REFERRALS` is off. Both come back as they were when it is turned on.

**Context.** Ari, 2026-11-21: "remove the referral for now, we will reintro later on. now its coast must just be totally free." No account had referred anyone (2026-11-19 read), and the week's wall was locking out the new Muse students it was meant to bring friends from.

**Decision.**
1. **`COAST_REFERRALS`, off unless set to `on`.** Read like `COAST_PAYWALL`. The referral code, tables, triggers and functions stay, so turning it back on needs no rebuild.
2. **Off, no week runs out, and no friend awards anything.** The night skips `expire_accounts` and the friends' month pass, and a friend's Canvas link or first work no longer calls `give_months` at once, so no friend's week or unlock reopens an account the admin ended. Friends are still counted (`referral_activations`), so the record is whole when it comes back on. With no Payment Link the night still reopens the locked (`nightly_accounts`).
3. **Off, the night reopens every account the wall locked**, through `reopen_locked` (migration 0189): a $0 comp through `record_payment`'s door to 31 days on, as the unlock did. An account the admin ended with End access (the admin page's button, `access_ended`, 0179) stays ended, and the purge still runs for those.
4. **Off, nobody is told about friends or a week.** `whoami` carries no `friends` block, no `week_ends` and no share lines, and the news stays stored, untaken. The locked connector says only that access ended. The account page, Settings plan, Today's notices and the wizard show no week, no link and no Bring 3 friends.
5. **Invite links still work** (Ari's choice): `/r/<code>` remembers the code for 30 days, as before, and opens the plain landing page. Who invited whom is still recorded, but nobody sees it.
6. **A reopened account is shown as plain free.** It has a $0 comp, so the plan names no subscription to manage or cancel unless Stripe opened one for the student (a payment it sent, a $0 card trial included, or a Stripe customer on record).
7. **Creators keep their links and Earn** (Ari's choice). A student who is not a creator gets the "Referrals are paused" page at `/earn`, and no Earn tab.
8. **Notes sharing stays** (Ari's choice). Muse still offers the `/n/` link after notes, and that page says only that Coast is free.
9. **The words everywhere are "Coast is free"**: the landing page, how it works, vs AIApply, the answer page and its schema, setup, the Muse guide, llms, the connector page and the shared-notes page. The terms (effective 2026-11-21) drop the Referrals section and the 7-day wording. The static copy is not behind the flag, so turning referrals back on needs a copy pass.

**Turning it back on.** Set `COAST_REFERRALS=on` and restore the copy. That night every account whose `expires_on` has passed locks, including every account `reopen_locked` reopened, unless its date is moved first. Decide what existing accounts get before turning it on. The database keeps counting friends while it is off (the referrer is still recorded, so activations still count and write friend news), but awards nothing: no friend's week and no unlock. When it comes back on, the stored news is told at once and the first night's `give_months` pass gives every week and unlock those counts have earned.

**Known gap.** With no Payment Link set (not production's shape) the account page draws no plan at all, as it did before this decision, so a student with a Stripe subscription sees no cancel line there and a creator's Earn is paused (Codex pass 3, P2s, left).

**Cost.** Every account costs its writing (about $1–3 a month) indefinitely, with no revenue and no friend asked for in return. Watch active accounts against that.
