---
title: "Follow-gate findings: can Coast verify an Instagram or TikTok follow?"
date: 2026-10-03
brief: 00-inbox/2026-10-03-follow-gate-research-brief.md
status: answered
---

# Follow-gate findings

Sources were read live on 2026-10-03. Quotes are from Meta's and TikTok's own
docs unless marked otherwise. Third-party sources are marked as such and are
used only for things the platforms don't document.

## Summary

| # | Question | Verdict |
|---|---|---|
| 1 | Does the User Profile API return a follow field? | **Yes** — `is_user_follow_business` |
| 2 | Can it be re-read weeks later? | **Conditional / undocumented** — no window is documented; must be tested |
| 3 | App review | **Yes, review required** — a student's DM is data from someone with no role on the app, which Meta only delivers after App Review (Advanced Access + Business Verification) |
| 4 | Do terms forbid follow-gating? | **Yes (Meta), effectively** — Meta's developer policy forbids incentivizing any action other than a short allow-list, and a follow is not on it. TikTok: no explicit developer rule found; Community Guidelines penalize "false incentives for engaging" |
| 5 | TikTok follower API? | **No** for a US commercial app. Export: **yes**, follower list with usernames + dates, JSON or TXT |

**Recommendation: honor system, with an optional DM handshake for Instagram
that verifies the handle but does not gate on the follow.** Reasoning at the
bottom.

---

## 1. Follow field — **Yes**

The field exists and is named exactly as the brief guessed. There is also the
reverse field.

- Doc (Instagram API with Instagram Login):
  https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api/user-profile
- Fields returned: `name`, `username`, `profile_pic`, `follower_count`,
  `is_user_follow_business`, `is_business_follow_user`, `is_verified_user`.
- Sample request quoted from the doc:
  > `curl -X GET "https://graph.instagram.com/v25.0/<INSTAGRAM_SCOPED_ID>?fields=name,username,profile_pic,follower_count,is_user_follow_business,is_business_follow_user&access_token=<INSTAGRAM_ACCESS_TOKEN>"`
- Permissions (Instagram Login path): `instagram_business_basic` and
  `instagram_business_manage_messages`.
- Permissions (Facebook Login / linked Page path), from
  https://developers.facebook.com/documentation/business-messaging/instagram-messaging/features/user-profile :
  `instagram_basic`, `instagram_manage_messages`, `pages_manage_metadata`,
  `pages_read_engagement`.
- Consent gate:
  > "User consent is set only when an Instagram user sends a message to your app user, or clicks an icebreaker or persistent menu."
  A comment alone is not enough; the doc says the call errors with
  "User consent is required to access user profile."
- Block: "If the Instagram user has blocked your app user, your app will not be
  able to view the Instagram user's information."

So steps 1–3 of the proposed design work as written: the DM both creates
consent and gives Coast the sender's IGSID, and one profile read returns
`username` (proves the handle) plus `is_user_follow_business`.

Caveat (third-party, not Meta): ManyChat users report the follow flag lagging
when someone follows and messages within seconds —
https://community.manychat.com/general-q-a-43/follows-your-account-condition-3626
("Manychat checks an older version of the follower count so it doesnt take into
account the recent follow"). Build a "check again" button, not a one-shot
verdict.

## 2. Re-check window — **Conditional (undocumented)**

- The User Profile doc states **no expiry** on consent and **no time window**
  for profile reads. Its only consent sentence is the one quoted above.
- The 24-hour window documented for Instagram messaging governs **sending**
  messages, not reading a profile:
  https://developers.facebook.com/documentation/instagram-platform/instagram-api-with-instagram-login/messaging-api
  > "Only after an Instagram user has sent your app user's Instagram professional account a message can your app send a message to the Instagram user."
  The same page notes the human-agent tag extends replies to 7 days.
- Adjacent limit on the same page:
  > "Messages in the Requests folder that have not been active for 30 days will not be returned in API calls"
  This is about conversations, not profiles, but it is a hint that stale
  Request-folder threads lose API visibility. Since a student who DMs a
  business they don't follow lands in Requests, this matters.
- No sanctioned "list my followers" or "does X follow me" endpoint exists
  outside messaging consent (brief's "already known" item — not contradicted).

**What this means:** periodic re-checks *may* work indefinitely, but Meta
doesn't promise it. Before building revocation on it, run the test: DM the
account from a test profile, read the profile on day 0, 2, 8 and 31, unfollow
in between, and record whether the call still succeeds and whether the flag
flips. Revoke-on-unfollow should be treated as best-effort either way.

## 3. App review — **Yes, App Review + Business Verification required**

Which login path: **Instagram Login** (Business Login for Instagram). Ari's
account only needs to be a Business or Creator account; no Facebook Page is
required. Doc: https://developers.facebook.com/docs/instagram-platform/overview
> "Your app serves Instagram professional accounts with a presence on Instagram only" and "Your app users use their Instagram credentials to log in to your app."

Access level:
> **Advanced Access** is needed "if your app serves Instagram professional accounts that you don't own or manage" and demands both App Review and Business Verification.

Coast's only app user is Ari's own account, which looks like Standard Access.
The webhooks doc closes that door:

- https://developers.facebook.com/docs/instagram-platform/webhooks
  > "Apps must be set to Live in the App Dashboard to receive webhook notifications."
- https://developers.secure.facebook.com/documentation/business-messaging/instagram-messaging/webhooks
  > "To get webhooks notification that include data owned or managed by people who do not have a role on your app, your app must have been approved in App Review. Your app user must have granted your app the prerequisite permissions.
  > If your app has not been approved, pending, or review is not needed, Webhooks will only be sent if the person using your app has a role on the app. You can only access data you own or administer."
- The Messenger webhooks doc says the same:
  https://developers.facebook.com/documentation/business-messaging/messenger-platform/webhooks
  > "Standard Access to receive notifications from people who have a role on your app, such as your app admins, developers or testers"

A student's DM is data owned by someone with no role on the app, so without
App Review the webhook never fires for real students. Standard Access works
only for testers (fine for development). For launch: App Review for `instagram_business_manage_messages`
with a screencast per permission, plus Business Verification (needs a
registered business — QuickBill's or a Coast entity). Meta publishes no
official review SLA; a third-party guide quotes "24 to 48 hours… may extend up
to a week" for complex apps
(https://singhamandeep.com/instagram-messaging-api-approval-getting-instagram_business_manage_messages-2026/).
Development with a tester list works under Standard Access before any review.

**Review risk:** the screencast would show "follow to unlock" — which runs
straight into question 4.

## 4. Platform terms — **Yes, Meta forbids it; TikTok discourages it**

**Meta.** Developer policy, Incentivization section:
https://developers.facebook.com/docs/apps/policies/policies-deep-dive/
> "Only incentivize a person to log into your App, enter a promotion on your App's Page or on Instagram, check-in at a place, or to use Messenger to communicate with your business. Don't incentivize other actions."

A follow is not on the allow-list. The same page gives "Incentivizing users to
like a Page or giving users the impression that liking a Page will be
rewarded" as a non-compliant example — the 2014 like-gating ban, still live.
Free product access in exchange for a follow is an incentive, and Coast would be
doing it through a Meta app, so the developer policy applies directly.

Corroboration (third-party): Gleam removed its "Follow on Instagram" action on
2016-06-01 citing this exact policy text —
https://gleam.io/faq/competitions/actions/why-cant-i-add-follow-on-instagram-action

Note the allow-list *does* include "use Messenger to communicate with your
business." Rewarding a DM is closer to allowed than rewarding a follow — the
handshake in step 2 of the design is fine on its own; the gate on
`is_user_follow_business` is the problem.

**TikTok.** No rule in the Developer Guidelines
(https://developers.tiktok.com/doc/our-guidelines-developer-guidelines)
addresses incentivized follows. The Community Guidelines, Integrity &
Authenticity (https://www.tiktok.com/community-guidelines/en/integrity-authenticity),
make content ineligible for the For You feed if it
> "tricks or manipulates others as a way to increase engagement metrics, such as 'like-for-like' promises and false incentives for engaging with content."

A real reward isn't a "false" incentive, so this isn't a clear ban, but
"follow to unlock" videos risk FYP suppression on the account Coast is trying
to grow.

## 5. TikTok — **No API; export yes**

- **Display API / Login Kit:** no scope returns a follower list or a follows-me
  flag. Scopes page: https://developers.tiktok.com/doc/tiktok-api-scopes —
  `user.info.stats` is "follower count, likes, following count, video count"
  only.
- **Research API** has a followers endpoint
  (https://developers.tiktok.com/doc/research-api-specs-query-user-followers,
  `POST /v2/research/user/followers/`), but eligibility is limited to
  > "independent and academic researchers who conduct research on a non-for-profit basis"
  (https://developers.tiktok.com/doc/about-research-api/). Coast doesn't
  qualify.
- **Data Portability API** returns the follower list
  (https://developers.tiktok.com/doc/data-portability-data-types — Posts and
  Profile scope: "A user's profile information, including their follower and
  following list", fields "Follower Date" and "Username"), but it is
  > "Available for TikTok users in the European Economic Area (EEA) or United Kingdom (UK)"
  (https://developers.tiktok.com/products/data-portability-api). Ari's US
  account is out.
- **"Download your data" export:** includes the follower list with username and
  follow date (same data types as above). Format choice is **TXT or JSON**
  (third-party: https://www.getphyllo.com/post/how-to-download-tiktok-data-see-everything-the-app-knows-about-you
  — "Select a file format: TXT or JSON"). In JSON it lives in `user_data.json`;
  generation takes "Typically 1 to 4 days" and the download is available for a
  limited window (third-party: https://listdiff.com/learn/who-doesnt-follow-me-back-tiktok).
  TikTok's own help page wouldn't render for fetching; confirm the exact path
  in the JSON on the first real export.

So a TikTok follow can be checked only by Ari requesting his export by hand
and uploading it — days of lag, manual, and the export doesn't prove the
handle a student types is theirs.

---

## Recommendation

**Honor system, not a verified follow gate.** Optional: keep the Instagram DM
code as handle verification and as a reason to start a conversation, but don't
read `is_user_follow_business` to grant or revoke access.

Why not the Instagram design:
1. It is technically feasible (Q1 yes), but gating on the follow is the exact
   action Meta's developer policy forbids (Q4). Coast would be doing it through
   a registered Meta app with Ari's account attached — the account the whole
   growth plan depends on. Enforcement risk lands on the asset being grown.
2. Revocation on unfollow rests on undocumented behavior (Q2).
3. If App Review is needed (Q3), the reviewer sees the gate in the screencast.

Why not the weekly export fallback:
1. Both exports are manual and slow. Instagram's "Download your information"
   does include a followers file (`followers_and_following/followers_1.json`,
   per third-party guides such as
   https://listdiff.com/instagram-followers-following-checker — not checked
   against Meta's own docs), but it isn't an API, and TikTok's takes 1–4 days.
2. Neither proves the student owns the handle they typed.
3. It's the same incentivized-follow practice, just checked by hand.

What honor system looks like: "Coast is free. If it helps, follow Ari on
Instagram and TikTok" — ask, don't gate. Keep the Stripe flag so a paid tier
or a hard gate can return later. If a hard gate is ever wanted, the compliant
version under Meta's own allow-list is **rewarding a DM** ("message us the
code to unlock"), not a follow — and that is buildable with steps 1–3 of the
design minus the follow check.

Open item if anyone revisits: the 31-day profile re-read test (Q2).
