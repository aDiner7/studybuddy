---
title: "Coast renews its own Canvas token"
date: 2026-09-05
status: accepted
owner: Ari
---

**Decision.** The daily sweep's first stage, `scripts/rotate_token.py`, lists
the account's tokens, finds its own by the prefix Canvas shows, and when that
token has seven days or fewer left it creates a replacement good for 119
days, verifies the replacement against `/users/self`, rewrites the
`CANVAS_TOKEN` line of `.env` atomically at mode 600, and only then deletes
the old token using the new one. Any failure at any step leaves `.env`
untouched, prints a WARNING, and the sweep continues on the old token.

This supersedes the "leave the expiry blank" instruction in
`scripts/set_canvas_token.sh`. Students now set the latest expiry Canvas
allows and never touch the token again.

**Why.** Canvas requires an expiry on a student's token and refuses one
more than 120 days out (`MAXIMUM_EXPIRATION_DURATION` in
`app/controllers/tokens_controller.rb`). A semester is longer than that, so
every student would otherwise hit a dead token mid-term, and the failure
would surface as a 401 in a launchd log nobody reads.

An expired token cannot mint its successor, so rotation has to run early. A
week out, once a day, gives seven attempts before the deadline.

**Verified live, 2026-09-05, on yu.instructure.com.** The tokens API accepts
a personal access token as the caller: list, create, show and delete all
returned 200 for a throwaway token, which was then deleted. The Canvas
source gates these actions only on `require_password_session`, which
rejects "remember me" browser sessions, not access tokens. Locked decision 1
(personal token, no OAuth, no developer key) stands.

**What it will not do.** It will not touch a token it cannot match uniquely
to the one in `.env`, so a second Coast clone on the same account keeps its
own token. It never prints a token value.

**When renewal fails anyway.** Every run writes `data/cache/canvas-token.json`
with the expiry it saw and the failure reason, if any, and the dashboard
reads it. A token inside its last week, an expired one, or a failed check
puts a red alert at the top of the page naming the reason and the fix, so a
broken renewal is seen on the first morning, not discovered as a 401 in a
log.
