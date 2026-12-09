---
title: "One shared OAuth client ships in the zip; students never open the Google Cloud console"
date: 2026-09-05
status: accepted
owner: Ari
---

**Supersedes** the Google Cloud walkthrough in the 2026-09-03 onboarding
decision, and the "fallback is sharing Ari's OAuth client" note in the
roommate-trial plan: the fallback is now the design.

**What was wrong.** Every student created their own Google Cloud project:
five console pages, two test users, three Branding fields the form marks
optional but publishing requires (found 2026-09-05), and a Publish click.
Skip the publish and every grant dies after seven days, which is what took
the author's own calendar and mail down on 2026-09-04. It was the longest
step in `SETUP.md`, the one `FEEDBACK.md` timed separately, and none of it
is the product.

**Decision.** There is one OAuth client, the author's, in the Google Cloud
project `canvas-agent-506919`, published to production. Its Desktop-app
client file is `credentials.json`, which `scripts/package.sh` copies into the
zip next to the code. A student's Google step is therefore two sign-ins and
nothing else: `connect_google.sh` sees the file and skips the console
entirely. The console walkthrough stays in the script only as the fallback
for a clone with no file (an author, or a fork).

**Why it is safe enough.** Google's own OAuth guidance says a Desktop-app
client secret cannot be kept confidential and is not treated as one; the
security of the flow rests on the per-user grant, PKCE, and the loopback
redirect, not on the secret. Each student's refresh tokens are issued to
their own account, stay on their machine in Git-ignored files, and carry
only `calendar.events`, `gmail.readonly` and `drive.file`. The author can
see nothing of theirs. What the author does hold is the ability to revoke
the client, which kills every student's grant at once. That is an accepted
availability risk, spelled out below, not a safety feature.

**What it costs, accepted.**
- The app is unverified, so each sign-in shows Google's "unverified app"
  interstitial; the student clicks Advanced, then the "Go to Coast" link.
  The docs say so. A Workspace policy, an account protection, or an
  exhausted user cap can refuse the sign-in outright instead; then the
  student is stuck and the author has to look.
- Google caps an unverified app at 100 users over its lifetime, and each
  student spends two of them (Gmail plus school account). Google's personal-use
  reading of that cap is people known personally to the developer. This
  decision covers that cohort only. A public launch with `gmail.readonly`, a
  restricted scope, requires Google verification first; being under the cap
  is not permission.
- `credentials.json` stays Git-ignored and is never committed. The zip is the
  distribution channel, and `package.sh` is the only thing that puts the
  file in it. A clone from GitHub has no client and falls back to the
  console walkthrough, which is the right behaviour for a stranger forking
  the code.
- A zip holder gains Coast's consent-screen identity for their own flows.
  They do not gain anyone's tokens or the Cloud project. The legitimate
  Coast flow receives the grant on the student's Mac and stores it there;
  software on that Mac could run its own authorization under the Coast name,
  or copy the stored grant, and neither the loopback redirect nor PKCE
  proves who the software is. The only provenance is the zip coming from
  Ari and nowhere else, and the docs say so. That is a wider radius than
  every student owning a client, and it is accepted for the trial.
- One client is one point of failure: if the author retires it, or Google
  suspends the project, every student's grants stop at once. Recovery is a
  new client in a new zip plus two sign-ins per student.

**Before each handoff, the author checks:** publishing status is In
production, the Calendar, Gmail and Drive APIs are enabled, and the user
count on the Audience page leaves room for two more.

**What this does not settle.**
- The Canvas side. `SETUP.md` still asks the student to create a personal
  access token, which the 2026-08-27 reversal decision called out as the
  distribution model Canvas's terms do not allow, and kept the tool
  personal-use only. Sharing a Google client changes nothing there. The
  roommate trial proceeds on Ari's explicit acceptance of that; it is not
  quietly superseded, and a launch needs the developer-key path.
- Tokens at rest. Grants are plaintext JSON, mode 600, Git-ignored. Google's
  policy asks for encrypted storage. Pre-existing, unchanged here, and a
  launch-time item (macOS Keychain).
