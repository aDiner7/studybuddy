# Deploying the hosted product

**Written:** 2026-09-07 · for the roadmap's Week 1 "deploy to staging" row.
One app on Fly.io (decision 2026-09-07), two processes from one image: `web`
(the site, the connector, the feed) and `worker` (the 01:00 nightly). Fly
Postgres beside it. `scripts/hosted_deploy.sh` does everything below that a
script can; the four things it cannot do are Ari's and listed first.

## Ari's four

1. **A Fly account**, signed in on this Mac: `fly auth login`. The CLI is
   installed (`brew install flyctl`, done 2026-09-07).
2. **A Google OAuth web client** in the Google Cloud console for the
   existing Coast project: type *Web application*, authorised redirect URIs
   `https://coast-school.fly.dev/auth/google/callback` and
   `https://coast-school.fly.dev/google/callback`. Its client id and secret
   go in `.env.hosted`. Sign-in uses only the basic profile scope, which
   needs no verification; Connect Google asks for `drive.file` and
   `calendar.events`, which run unverified for the cohort (test users on
   the consent screen, seven-day grants) until Google's review clears.
3. **An Anthropic API key** for syllabus extraction, in `.env.hosted`.
4. **`.env.hosted`** at the repo root, git-ignored like `.env`:

   ```
   COAST_GOOGLE_CLIENT_ID=...
   COAST_GOOGLE_CLIENT_SECRET=...
   ANTHROPIC_API_KEY=...
   SENTRY_DSN=            # optional
   ```

## The deploy

```bash
./scripts/hosted_deploy.sh
```

What it does, in order: creates the app and the Postgres cluster if absent
and attaches them; generates and sets, once, the token-encryption key
(`COAST_MASTER_KEYS`, `k1:<base64>`), the CSRF secret and the app role's
password; sets the Google pair and the API key from `.env.hosted`; derives
the two database URLs (migrations as Fly's owner user, the app as
`coast_app_login`, which the release command creates from the password);
deploys; checks `/health`.

The release command is `python -m coast_server.migrate`: it brings the
schema to head and creates or re-keys two logins from their passwords:
`coast_app_login`, a member of `coast_app` and nothing else, which every
request uses under row-level security; and `coast_billing_login`, a
member of `coast_billing`, which alone may record a payment, expire or
purge an account, read the payout ledger and mark it paid, and which can
reach no private table. The webhook, the admin page, the comp command
and the nightly expiry connect as the second; the isolation suite proves each role's
limits.

## Every merge after that

Nothing deploys on a merge (decisions 2026-10-02): the deploy is `fly
deploy` by hand from a detached `origin/master` worktree, once the
post-merge gate is green on the merged commit's tree. `.github/workflows/deploy.yml` runs
the same `fly deploy` on demand from the Actions tab and no longer by
itself. It needs the `FLY_API_TOKEN` repository secret, a deploy token for the
app: `fly tokens create deploy --app coast-school`, pasted under the
repository's Actions secrets. Until it exists the workflow fails and says
so. The script above stays the way secrets are set and the first deploy
is made; the workflow only ships code.

## After the first deploy

- Open `https://coast-school.fly.dev`, sign in with Google, paste a Canvas
  token, subscribe to the feed, add the connector in Claude, create the
  scheduled task from the text on the page. That is onboarding as the
  cohort will see it; time it.
- The worker runs the night at 01:00 New York. To run one now:
  `fly ssh console --app coast-school -C "python -m coast_server.nightly"`.
- Rewrite a student's chapters in the current notes format (they queue for
  the agent's next run): `fly ssh console --app coast-school -C "python -m
  coast_server.restage_notes --email <sign-in email> [--course ECO-1010]"`.
- Give an account a free month (or `--until YYYY-MM-DD`):
  `fly ssh console --app coast-school -C "python -m coast_server.comp <email>"`.
- Logs: `fly logs --app coast-school`. Errors reach Sentry when a DSN is set.
- Rotate the encryption key: set `COAST_MASTER_KEYS=k2:<new>,k1:<old>`,
  run a rewrap over `student_secrets` (a script for the Week 3 hardening
  row), then drop `k1`.

## Rollback

`fly releases --app coast-school` lists releases; `fly deploy --image
<previous image>` redeploys one. Migrations are additive; a rollback of the
code keeps the schema, which every earlier revision tolerates because each
adds columns and tables and drops nothing.

## Untrusted documents

A LaTeX draft compiles inside a sandbox: bubblewrap in the image (only
the TeX install and the warmed package cache readable, the job directory
writable, no network, a scrubbed environment, Tectonic's untrusted mode),
sandbox-exec on a Mac for the suite. Without a sandbox a confined compile
is refused, never run loose; the suite proves a canary outside the job
directory never reaches the PDF or the log. The diagram renderer's
Chromium runs with every hostname resolving to nothing and a dead proxy,
so a diagram naming an image URL fetches nothing.

## Backups and key rotation

With `COAST_BACKUP_KEY` (32 bytes, base64, its own key) and the four
`COAST_R2_*` secrets set, the worker takes an encrypted `pg_dump` at
04:00 campus time, privileges included so a restore brings the role boundary
back with the rows, and keeps thirty days in the bucket. The database
password reaches `pg_dump` through its environment, never its arguments. `python -m
coast_server.backup restore <object key> <target url>` restores one into an
empty database; the suite rehearses dump, encrypt, decrypt and restore
against a throwaway cluster on every run. Roles are the cluster's and a dump
carries none, so the restore first creates, unable to log in, each role the
dump's grants and policies name and the target lacks: today `coast_app`,
`coast_billing` and Fly's owner user `coast_school`. Connect as a user who
may create roles, or it stops and prints the `CREATE ROLE` lines to run.
The real thing was drilled once, 2026-09-17: the day's object fetched
through the app, decrypted with the key kept off Fly (compare keys by
`sha256` prefix, never by value), and restored into a local Postgres 18;
the client must be at least the server's major version, so Homebrew's
`postgresql@18`, not the 16 the tests use. To rotate the token key, set
`COAST_MASTER_KEYS=k2:<new>,k1:<old>`, run `python -m coast_server.rewrap`
(every stored secret is re-wrapped, nothing decrypted), then drop `k1`.

## The on-call alert

Two secrets. `COAST_ALERT_URL`: the worker checks every linked student's
night at 07:00 campus time and POSTs one message listing any run that
failed, stopped part way, is still open, or never started; an ntfy.sh
topic URL (`https://ntfy.sh/<a long random topic>`, the ntfy app on the
phone subscribed to it) needs no account. Since 2026-09-17 the same
message carries the agent's half of the night, which a clean run hides:
an active student with work waiting 36 hours and no agent call (never
connected, authorised but never used, or gone silent, with any claims
it abandoned), an agent that skipped items citing the AI policy in the
last day, and, once, courses with no syllabus read two nights after
sign-up. Each line names the likely cause; counts and opaque ids only.
Where backups are configured, it also says when the newest successful
one is older than this morning's (the worker marks each success in
`clock_marks`; 2026-09-17, a placeholder R2 endpoint had failed every
backup with only a log line to show for it).
A clean night is logged, not
sent. The check runs once a day however often the worker restarts: the
day is claimed by a row in `clock_marks` (2026-09-17, after a day of
deploys sent the same alert three times). `COAST_HEARTBEAT_URL`: pinged after every night; a healthchecks.io
check with a 26-hour grace period alerts when the ping stops, which is
the case the 07:00 check cannot see because the worker itself is down.
To test the alert: `fly ssh console -C "python -m coast_server.alert"`
after forcing a failure, for example by setting a wrong Canvas token on a
test account.

## The marketing page

Since 2026-09-13 the product serves the marketing page at `/` to anyone
not signed in (`site.py`); a signed-in student still lands on the
dashboard, the page's "Sign in" link is `/auth/google`, and every
"Start your first month" button lands on `/signup` (there is no
waitlist since 2026-09-14). So the site
and the app share one host, one certificate and, when one is chosen,
one domain. The page is authored in the sibling `coast-site-design`
repo; its `site/build.py` writes `site/hosted/`, split into a
stylesheet, a script, the Inter font and ten screenshots (five tabs,
each at desktop and phone width) because the strict
Content-Security-Policy allows nothing inline, and
`scripts/site_sync.sh` copies those into `src/coast_server/static/`.
Commit the copies: the image is built from this repo alone. The
claude.ai artifact of the page stays as the poster's QR target until the
domain exists.

## A custom domain

Coast's is `usecoast.app`, bought at Cloudflare on 2026-10-05 and live
from Fly v458 (PR 125). The apex and `www` each have an A and an AAAA
record pointing at Fly, with Cloudflare's proxy off so Fly can issue the
certificates. For a new domain it is one variable:

```bash
DOMAIN=app.coast.school ./scripts/hosted_deploy.sh
```

That requests the certificate from Fly, prints the DNS records to set at
the registrar (an A and an AAAA for an apex, a CNAME for a subdomain, plus
the acme challenge record Fly asks for), sets `COAST_BASE_URL` to the
domain, and redeploys. The fly.dev name keeps working beside it. Then:

- `fly certs check --app coast-school <domain>` until it reports issued.
- The Google OAuth web client gets the two callback URIs on the new
  domain; the fly.dev pair can stay during the switch.
- Pages asked for on another host (`www`, the fly.dev name) move to
  `COAST_BASE_URL`'s with a 301 (`one_address` in `app.py`). `/mcp`,
  `/.well-known/`, `/feed/`, `/health` and both Google callbacks answer
  in place, and `/oauth/authorize` moves whole, so its sign-in happens on
  the host Google returns to.
- Students who already subscribed to the calendar feed keep working: the
  feed URL is served on both hosts. Connectors keep working too: one
  registered at `coast-school.fly.dev/mcp` still answered after the
  switch (checked on v458), so no student has to reconnect. New
  connectors use the new domain's `/mcp`. Moving an existing one means
  Disconnect and Add in Claude, which drops its tool permissions.

Nothing else in the app knows its host: every absolute URL, the Origin
check on state-changing posts, HSTS and the secure-cookie flag come from
`COAST_BASE_URL`.

## Migrating a local build's semester

After the student has signed in, pasted the Canvas token and had one
ingest (so the course rows exist), run on the worker with the folder
copied up, or from a machine that can reach the database:

```bash
python -m coast_server.import_local /path/to/data --email <sign-in email>
```

It imports every extract (a past term's course is kept but not current),
the registrar timetable with credits, the prior GPA, the study
preferences, every note with its quiz and diagram, every homework draft
and every mock exam, each as a done work item with one submission, keyed
on the file's hash so a re-run adds nothing. Old Google Doc links are kept
as links only; the first night makes fresh Docs under the hosted client.
Tokens are never imported. Rehearsed 2026-09-07 over Ari's own folder
into a throwaway database: 13 extracts, 37 notes with 307 quiz questions
and 37 diagrams, 6 drafts, 3 papers, 10 timetable rows, nothing skipped.
The local scheduled jobs are removed with the local build's own
installer (now retired; see
`decisions/2026-10-01-the-local-build-is-retired.md`).

## Stripe

In the Stripe dashboard: a recurring price of $15 a month, a Payment
Link for it (its URL and its `plink_` id), a customer portal with
cancellation on and its no-code login link, and a webhook endpoint at
`https://<host>/stripe/webhook` sending `checkout.session.completed` and
`invoice.paid`, whose signing secret is `COAST_STRIPE_WEBHOOK_SECRET`.
Set `COAST_PAYMENT_LINK`, `COAST_PAYMENT_LINK_ID` and
`COAST_BILLING_PORTAL`. A paid session in dollars on the link activates
the matching account for a month plus three days of grace; each paid
`subscription_cycle` invoice moves the expiry to its period's end plus
the grace; a session on any other link, an unpaid, free or foreign-
currency charge, and the subscription's first invoice (the checkout's own
charge) buy nothing. A student cancels in the portal; no renewal arrives
and the night expires the account. A payment under an email nobody has
signed in with is held and claimed at that email's first sign-in: an
opening payment as a month from that day, a renewal as the period it
paid for. A `client_reference_id` on the link is a referral
code; the referrer's ledger gains $10 when a referred opening month
clears, once per referred student, never on a renewal or a
self-referral. Each student
names how to be paid (a Venmo or Zelle handle) beside their referral link.
`COAST_ADMIN_EMAILS` names who may open `/admin/referrals`: the ledger
with handles, a CSV, and a Mark-paid button per bounty; the money itself
moves by hand, and on the first of each month the 07:00 check sends what
is owed. The site's `[PAYOUT METHOD]` and `[PAYOUT SCHEDULE]` are what
that page implements: by hand to the named handle, monthly.
The night moves an account past its date to read-only and deletes one
read-only for thirty days.

## Privacy policy and terms

Served at `/privacy` and `/terms`, the URLs Google's verification form
asks for. The text is in `coast_server/legal.py`, drafted 2026-09-07 from
the decisions and awaiting Ari's approval; `COAST_SUPPORT_EMAIL` fills
the contact line, and `[REFUND WINDOW]` in the terms is the same open
placeholder as on the site. Every promise in the policy is one the code
keeps; change the code first if a promise must change.

## Not yet

The first real nightly runs on the deployed app.

Secrets, as of 2026-09-13. Set: the backup key (its copy is at
`~/.config/coast/backup.key`; a backup cannot be read without it, and Fly
is not the only place it may live), the ntfy alert topic
(`~/.config/coast/alert_topic.txt`, subscribe to it in the ntfy app),
`COAST_ADMIN_EMAILS` and, since 2026-09-14, `COAST_SUPPORT_EMAIL`
(support@usecoast.app since 2026-10-13, which also fills the site footer; it was owner+coast@example.com from 2026-09-15, after Google disabled coastschoolsupport@gmail.com on 2026-09-14). Still
unset, each needing an account only Ari can open, and each a no-op in the
code until it is:

- Stripe: `COAST_STRIPE_WEBHOOK_SECRET`, `COAST_PAYMENT_LINK`,
  `COAST_PAYMENT_LINK_ID` and `COAST_BILLING_PORTAL`. Nobody can pay
  until these are set. `COAST_SEMESTER_ENDS`, set on 2026-09-13, is read
  by nothing since the monthly price (2026-09-14) and can be unset.
- Cloudflare R2: `COAST_R2_ENDPOINT`, `COAST_R2_BUCKET`,
  `COAST_R2_ACCESS_KEY`, `COAST_R2_SECRET_KEY`. No backup runs until the
  bucket is named.
- healthchecks.io: `COAST_HEARTBEAT_URL`. Without it a dead worker is
  silent.
- Sentry: `SENTRY_DSN`. The web and worker processes both report; the
  worker's logged failures (a failed night, backup or check) arrive as
  events.

Set any of them with `fly secrets set NAME=value --app coast-school`; the
machines restart on their own.
