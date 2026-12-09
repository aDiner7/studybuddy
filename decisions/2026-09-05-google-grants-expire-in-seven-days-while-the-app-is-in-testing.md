---
title: "Google grants expire in seven days while the consent screen is in Testing"
date: 2026-09-05
status: accepted
owner: Ari
---

**Supersedes one claim in the 2026-08-27 calendar-sync revision:** that the
`calendar.events` grant "lives in `token.json` indefinitely". It does not.

**What happened.** On 2026-09-04 at about 19:00 EDT the calendar grant
(`token.json`) and the school-mail grant (`token-school.json`) both began
failing refresh with `invalid_grant: Token has been expired or revoked`.
The daily job's calendar write and mail watch stages failed on the 20:07
light run and the 07:00 full run on 2026-09-05. The Drive grant
(`token-drive.json`), on the same OAuth client, kept working.

**Why.** Both dead grants were issued on 2026-08-28. The Drive grant was
issued around 2026-09-02. A Google Cloud project whose OAuth consent screen
has user type External and publishing status **Testing** issues refresh
tokens that expire after seven days. Two grants on two different accounts
dying at the same hour, exactly a week after they were made, while a younger
grant on the same client survives, is that rule and nothing else. The Drive
grant is due to die around 2026-09-09 unless it is reissued after the fix.

**Decision.** The consent screen is published to **Production** before any
grant is reissued, so the new refresh tokens have no expiry. Google shows an
"unverified app" interstitial in Production for an app with sensitive scopes;
that is accepted, the project is the student's own. Tokens issued while the
app was in Testing keep their seven-day expiry, so publishing alone is not a
fix: all three tokens are deleted and re-granted afterwards.

**Consequence for onboarding.** `SETUP.md` step 3 and `connect_google.sh`
step 4 of 5 gain the publish step. Publish app stays greyed out, with a
misleading "configuration is incomplete" banner, until Branding has a home
page URL, a privacy policy URL and an authorised domain, none of which the
form marks required; the Coast GitHub page and `github.com` satisfy it.
Without publishing, every student's calendar and mail stop a week after
setup, silently except for the job log.

**Also learned today.** The Drive consent flow landed on the school account
three times in a row from the same account chooser; the Docs and recording
inbox live in the Gmail Drive, so the grant must be made as the Gmail. The
old grant's account can be read back with `about().get(fields="user")`
before it is thrown away, which is how this was caught.
