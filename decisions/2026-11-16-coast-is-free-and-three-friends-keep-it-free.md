---
title: "Coast is free: 7 days, then three friends keep it free"
date: 2026-11-16
status: accepted
owner: Ari
---

# Coast is free: 7 days, then three friends keep it free

Supersedes the price in [Coast is $4.99 a month after a 7-day free trial](2026-11-12-coast-is-four-ninety-nine-a-month.md) and the reward in [Three activated friends earn a free month](2026-11-14-three-activated-friends-earn-a-free-month.md). The rest of 2026-11-14 stands: what activates a friend (linked Canvas and a first piece of school work accepted), a proof counted once ever, the pinned logins, and the purge hold for an expired account with a counted friend.

**Context.** Ari, 2026-11-16: "remove the pay gate for now, we're making it free again, but after a week you have to refer 3 friends to continue", and later, "free for now, may charge later once we have PMF". On 2026-11-02 there were 19 connected accounts and 0 referrals. Stripe had taken no payment at $4.99.

**Decision.**
1. **Coast is free.** The free week stays as it is: 7 days from the agent's first call, then read-only.
2. **Three activated friends unlock Coast for good** (`students.unlocked_at`, migration 0177). There is no end date: expiry and purge skip an unlocked account the way they skip a founder. The unlock reopens a read-only account. A fourth friend earns nothing more. Referrers 0173 had already counted three friends for are unlocked by the night's pass.
3. **A friend proves who they are one of two ways** (Ari asked how else to verify a friend than a Canvas token): a Canvas login Coast proved with a token, as before, or a school email, meaning the address Google verified at sign-in, at a domain ending in `.edu`, lowercased and with any `+tag` removed. Either one counts once, ever. The referrer needs one of the two as well, and the friend's must differ from it. A Canvas login the extension names is recorded too (see How a friend is checked).
4. **The Subscribe buttons are off** unless `COAST_PAYWALL=on`. The Stripe code, the webhook and the Payment Link settings stay so that existing subscribers keep renewing and charging can come back. Ari cancels any live subscriptions in Stripe himself.
5. **Students whose week already ended get nothing new.** They stay read-only until three friends unlock them.
6. **The student's agent tells them about friends** (Ari, 2026-11-16, migration 0178). `whoami`, which Muse calls at the start of every run, carries `friends`: how many joined, how many started (counted toward the three), how many more are needed, whether Coast is free for good, the link, and each join or start not yet told, named by a masked address as the Inbox names friends. Muse says it once, in one line. A creator gets none.
7. **The words**: "7 days free, then free for good once 3 friends start using Coast", on the landing page, the terms (effective 2026-11-16), setup, the dashboard, the account page, Earn and the agent's paywall line.

**How a friend is checked** (Ari's choice, 2026-11-16, after two Codex passes found the same gap twice). Coast keeps a permanent list of every identity an account has ever held: each Canvas login (proved, or only named by the extension) and each school email. The database writes it whenever a login or address changes. When an account is deleted its identities go, except a counted friend's and a pinned referrer's, which stay, naming no account, and the privacy page says so. A friend counts only when none of their identities belongs to their referrer, to a counted friend, or to a referrer with counted friends. Each identity is locked while it is checked, so two accounts sharing one cannot both count at once. The upgrade fills the list from every account and from the friends 0173 counted.

**Accepted risks.**
- A referrer made a creator in the same instant a friend joins can keep one news row that is never told, holding that friend's masked address until the referrer's account is deleted. Locking against it could deadlock the referral path (Codex passes 7 and 8).
- Friend news is removed as it is handed to the agent. If the answer never reaches it, or the agent ignores the rule, that one line is lost; the counts still show it (Codex pass 6).
- Two rare simultaneous actions on the same friend can collide, so one fails and is retried, for example a submit that counts a friend (Codex pass 4).
- One student with one school address can count a second account of their own. Their main account is proved only by a Canvas token with a personal Gmail; the second signs in with their `.edu` address and has the extension name an invented login. Requiring an email-proved friend to have a proved login would close this, but it would shut out the Miami students the email proof is for (Codex pass 3).
- A login gained after the check is not checked again. If a referrer later links a login that was counted as their friend's, the friend stays counted. That costs at most the friends already counted (Codex pass 3).
- A login the extension names unchecked can block a real student. An account can name another student's Canvas login, and if it is counted first, that student is later refused as a friend even with a token. This blocks only their counting as someone's friend, never their own Coast or Canvas link. Letting a proved login through would let one person count twice (security review, 2026-11-16).
- The extension's listing is not checked, so a person who controls several verified `.edu` Google accounts and invents a Canvas login for each could count more than once. What limits this is how many school accounts they hold, plus a finished piece of school work on each.
- A non-US school (no `.edu`) proves only by token.
- A creator's link earns nothing, since creators are paid cash on payments and there are no payments now.
- An owed month for a referrer with a Stripe customer stays for Approve's $4.99 credit.

**Cost.** Each unlocked student costs that month's writing (about $1–3) indefinitely, with no revenue. Watch the number of unlocked accounts against active ones. Charging again is a new decision, and it must say what unlocked students get.
