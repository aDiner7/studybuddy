# StudyBuddy's Reacher

Decision: `decisions/2026-10-19-careers-checks-a-guessed-address-with-its-own-reacher.md`.
Config: `deploy/reacher/fly.toml`. Reacher (reacherhq/check-if-email-exists v0.11.8; its `backend`
and `core` crates are AGPL-3.0) asks a company's mail server whether one guessed address exists.
It stops before sending anything. StudyBuddy runs it unmodified, as a separate service no student
reaches directly.

It is its own Fly app, `studybuddy-reacher`, with no services and no public IP. The web app reaches it at
`http://studybuddy-reacher.internal:8080/v1/check_email`, sending the shared secret in the
`x-reacher-secret` header. "Private" means Fly's private network for this organisation, which
includes anyone holding a WireGuard peer on it, not only Fly-hosted apps.

**Limits.** Reacher's own throttle (10 a minute, 200 a day) is pacing only, never the cap. It counts
in memory, per machine, resets on a restart, and admits concurrent checks before counting them
(Codex, PR 295). The cap is StudyBuddy's own: 20 a domain, 200 a day and 30 a student, counted in
Postgres under one lock before every ask (`careers_people.check`).

**Memory.** 512 MB is not measured. The image runs chromedriver beside Reacher, and v0.11.8 verifies
Yahoo and Hotmail consumer addresses through a headless browser. Before the first student uses it,
watch `fly machine status` and the app's memory graph through ten real checks, including one at a
Hotmail domain, and raise `memory` in `fly.toml` if it nears the limit.

## Deploy

The shared secret is made once, kept in one shell variable, and handed to both apps on standard
input. It never appears in a command line, the process list or shell history. `printf` is a shell
builtin, so the value is never an argument either.

```bash
fly apps create studybuddy-reacher --org personal
set +x; SEC=$(openssl rand -hex 32)
printf 'RCH__HEADER_SECRET=%s\n' "$SEC" | fly secrets import -a studybuddy-reacher --stage
printf 'STUDYBUDDY_REACHER_URL=http://studybuddy-reacher.internal:8080\nSTUDYBUDDY_REACHER_SECRET=%s\n' "$SEC" | fly secrets import -a studybuddy-school --stage
unset SEC
fly deploy --config deploy/reacher/fly.toml
```

To rotate the secret, run the same three lines from `set +x` to `unset SEC`, then deploy both apps.
StudyBuddy checks nothing until both secrets are on the web machines (its next deploy).

## Check

- `fly ips list -a studybuddy-reacher` lists no addresses. A public IP must never be allocated.
- From a web machine, one check, with the secret read from that machine's own environment inside
  Python. It is never expanded on the laptop and never an argument:

  ```bash
  fly ssh console -a studybuddy-school -C 'python -c "import os, json, urllib.request as u; print(u.urlopen(u.Request(os.environ[\"STUDYBUDDY_REACHER_URL\"] + \"/v1/check_email\", data=json.dumps({\"to_email\": \"zq7x-nobody-1931@microsoft.com\"}).encode(), headers={\"x-reacher-secret\": os.environ[\"STUDYBUDDY_REACHER_SECRET\"], \"content-type\": \"application/json\"}), timeout=30).read()[:300])"'
  ```

  `is_reachable` should be `invalid`.
- The same request without the header is refused before any check: `400 Missing request header
  "x-reacher-secret"` (seen 2026-10-19).

## Stop

- Pause it: `fly scale count 0 -a studybuddy-reacher`. StudyBuddy treats an unreachable Reacher as no
  check, and a guess stays `guessed`.
- Turn it off in StudyBuddy: `fly secrets unset STUDYBUDDY_REACHER_URL -a studybuddy-school`.
- Remove it: `fly apps destroy studybuddy-reacher`.

It reverts (the decision's own list) if most providers answer `unknown`, if verified sends
bounce like guessed ones, or if its IP is blocklisted.

## What StudyBuddy checks before asking

StudyBuddy looks up the guessed domain's mail servers (MX, then A and AAAA) first. It never asks
Reacher about a domain where any mail server sits on a non-public address. That covers private,
loopback, link-local and Fly's own `fdaa:` addresses. It also never asks about a domain with no
mail server or a null MX. Such a guess is noted `mail_not_public`.

**Accepted gap:** Reacher looks the domain up again when it asks. A domain that changes its
answers in the seconds between the two lookups is not caught (DNS rebinding). Reacher's own
machine holds no secrets beyond its header secret, and StudyBuddy's apps listen on no mail port.
