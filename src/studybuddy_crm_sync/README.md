# studybuddy_crm_sync — pull StudyBuddy signups into Twenty CRM

Runs on Ariel's Mac. It **pulls** new StudyBuddy signups from the hosted Postgres
(on Fly) and upserts each one into a local [Twenty](https://twenty.com) CRM as
a Person. Hosted StudyBuddy never calls Twenty; all the CRM logic is here.

It reads StudyBuddy through one least-privilege door, `crm_signups` (migration
0135), as the role `studybuddy_crm_reader`, over a read-only transaction. That role
can do nothing else: no table grants, so a leak of its credentials exposes
only the six columns the door returns.

## What gets written

For each signup a Twenty Person is upserted, keyed on the custom field
`studybuddyUserId` (the dedupe key), so a rerun never creates a duplicate:

| Twenty field (default API name) | value |
| --- | --- |
| `name` (`{firstName, lastName}`) | StudyBuddy name split on whitespace, else the email local part |
| `emails` (`{primaryEmail}`) | StudyBuddy email |
| `contactType` (select) | `STUDENT_USER` |
| `school` (text) | university name (may be null) |
| `leadSource` (select) | `STUDYBUDDY_SIGNUP` |
| `signedUpToStudyBuddy` (boolean) | `true` |
| `studybuddyUserId` (text) | StudyBuddy student id — **dedupe key** |
| `socialHandle` (text) | Instagram handle (may be null) |

Field API names and the two select values are configurable (see
[Configuration](#configuration)); the table shows the defaults.

## Install

The sync talks to Postgres through `psycopg`, which is an optional dependency.
Install it with the `crm-sync` extra:

```sh
pip install -e ".[crm-sync]"
```

Or, when running straight from the repo without installing the package, just
pull in the driver:

```sh
pip install "psycopg[binary]"
```

## One-time setup

### 1. Custom fields in Twenty

In Twenty, open **Settings → Data model → Person** and add the custom fields
above (`contactType`, `school`, `leadSource`, `signedUpToStudyBuddy`, `studybuddyUserId`,
`socialHandle`). `name` and `emails` are built in. For the two selects add the
options `STUDENT_USER` and `STUDYBUDDY_SIGNUP`.

After creating them, confirm the tool and Twenty agree:

```sh
python -m studybuddy_crm_sync --check-fields
```

### 2. Twenty API key

Create an API key in **Twenty → Settings → APIs & Webhooks**, and save it to a
file readable only by you:

```sh
mkdir -p ~/twenty
printf '%s' 'YOUR_TWENTY_API_KEY' > ~/twenty/api-key.txt
chmod 600 ~/twenty/api-key.txt
```

The key is read from this file at run time and is never printed or logged.
Override the path with `TWENTY_API_KEY_FILE`.

### 3. A read-only StudyBuddy login

The door needs a login that is a member of `studybuddy_crm_reader`. On the Fly
Postgres cluster, mint one once (`<pg-app>` is the database app, e.g.
`studybuddy-school-db`). Minimal, as an operator with psql access:

```sh
# Set a password secret on the web app so the release command keeps the login
# in sync on every deploy (optional but tidy — mirrors the app/billing roles):
fly secrets set STUDYBUDDY_CRM_ROLE_PASSWORD="$(python3 -c 'import secrets;print(secrets.token_urlsafe(32))')" -a studybuddy-school

# Or create the login directly on the cluster, once:
fly ssh console -a <pg-app> -C "psql -U postgres -c \
  \"DO \$\$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='studybuddy_crm_login') \
    THEN CREATE ROLE studybuddy_crm_login LOGIN PASSWORD 'CHOOSE_A_PASSWORD' IN ROLE studybuddy_crm_reader; END IF; END \$\$;\""
```

If you set `STUDYBUDDY_CRM_ROLE_PASSWORD`, the next deploy's release command
(`db.migrate`) creates/re-keys `studybuddy_crm_login` as a member of
`studybuddy_crm_reader`, exactly as it does for `studybuddy_app_login`.

### 4. The tunnel to Fly Postgres

Open a proxy to the cluster in one terminal and leave it running:

```sh
fly proxy 15432:5432 -a <pg-app>
```

Then point the tool at it (the password is `studybuddy_crm_login`'s):

```sh
export STUDYBUDDY_CRM_DATABASE_URL='postgresql://studybuddy_crm_login:PASSWORD@127.0.0.1:15432/<dbname>'
```

The connection URL carries the reader's password; it is never printed or
logged, and is redacted from any error message.

## Environment variables

| var | default | meaning |
| --- | --- | --- |
| `STUDYBUDDY_CRM_DATABASE_URL` | — (required) | read-only StudyBuddy Postgres URL (via the proxy) |
| `TWENTY_BASE_URL` | `http://localhost:3000` | Twenty REST base URL |
| `TWENTY_API_KEY_FILE` | `~/twenty/api-key.txt` | file holding the Twenty API key |
| `STUDYBUDDY_CRM_STATE_PATH` | `~/Library/Application Support/studybuddy-crm-sync/state.json` | cursor file |
| `TWENTY_CONTACT_TYPE` | `STUDENT_USER` | value for the `contactType` select |
| `TWENTY_LEAD_SOURCE` | `STUDYBUDDY_SIGNUP` | value for the `leadSource` select |
| `TWENTY_FIELD_<NAME>` | — | override a field API name, e.g. `TWENTY_FIELD_STUDYBUDDY_USER_ID=studybuddy_id` |

`<NAME>` is one of `NAME`, `EMAILS`, `CONTACT_TYPE`, `SCHOOL`, `LEAD_SOURCE`,
`SIGNED_UP`, `STUDYBUDDY_USER_ID`, `SOCIAL_HANDLE`.

## Configuration file (optional)

Field names and the select values may also live in a JSON file passed with
`--config`. **Never put a secret in it.** Env vars win over the file.

```json
{
  "twenty_base_url": "http://localhost:3000",
  "contact_type_value": "STUDENT_USER",
  "lead_source_value": "STUDYBUDDY_SIGNUP",
  "fields": { "studybuddy_user_id": "studybuddyUserId", "social_handle": "socialHandle" }
}
```

## Running

Run from the repo so `src` is importable, or install the package. With the venv
active and the proxy up:

```sh
# Preview: reads StudyBuddy and looks records up in Twenty, writes nothing, cursor unchanged
python -m studybuddy_crm_sync --dry-run --verbose

# Real pull
python -m studybuddy_crm_sync --verbose

# Re-pull from a specific instant (overrides the stored cursor)
python -m studybuddy_crm_sync --since 2026-10-01T00:00:00+00:00

# Cap one run
python -m studybuddy_crm_sync --limit 100
```

Flags: `--dry-run`, `--since ISO`, `--limit N`, `--state PATH`, `--config PATH`,
`--check-fields`, `-v/--verbose`.

### The cursor

The last signup upserted is remembered as `(created_at, id)` in the state file,
written atomically. The cursor advances only past records that upserted
cleanly; a failed record stops the run and the cursor does not move past it, so
the next run retries it. `--dry-run` never moves the cursor. Delete the state
file (or use `--since`) to re-pull from further back — reruns are idempotent.

### Exit status

`0` clean run (or all fields present); `1` the run stopped on a record, or a
field is missing; `2` a configuration error.

## Scheduling with launchd (every 15 minutes)

The job needs the `fly proxy` tunnel up. The simplest reliable setup is a
wrapper that (re)establishes the proxy if needed, then runs the sync. Save this
as `~/bin/studybuddy-crm-sync.sh` and `chmod +x` it:

```sh
#!/bin/bash
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/bin:/bin:/usr/local/bin:$PATH"
export STUDYBUDDY_CRM_DATABASE_URL='postgresql://studybuddy_crm_login:PASSWORD@127.0.0.1:15432/<dbname>'
export TWENTY_BASE_URL='http://localhost:3000'

# Keep a background proxy alive (no-op if already listening on 15432).
if ! nc -z 127.0.0.1 15432 2>/dev/null; then
  nohup fly proxy 15432:5432 -a <pg-app> >/tmp/studybuddy-crm-proxy.log 2>&1 &
  sleep 5
fi

cd ~/projects/coast
exec ./.venv/bin/python -m studybuddy_crm_sync --verbose
```

Then the plist at
`~/Library/LaunchAgents/com.studybuddy.studybuddy-crm-sync.plist`:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.studybuddy.studybuddy-crm-sync</string>
  <key>ProgramArguments</key>
  <array>
    <string>~/bin/studybuddy-crm-sync.sh</string>
  </array>
  <key>StartInterval</key>
  <integer>900</integer>
  <key>RunAtLoad</key>
  <true/>
  <key>StandardOutPath</key>
  <string>~/Library/Logs/studybuddy-crm-sync.log</string>
  <key>StandardErrorPath</key>
  <string>~/Library/Logs/studybuddy-crm-sync.err.log</string>
</dict>
</plist>
```

Load, check, and unload:

```sh
launchctl load  ~/Library/LaunchAgents/com.studybuddy.studybuddy-crm-sync.plist
launchctl list | grep studybuddy-crm-sync
launchctl start com.studybuddy.studybuddy-crm-sync      # run once now
launchctl unload ~/Library/LaunchAgents/com.studybuddy.studybuddy-crm-sync.plist
```

### Logs

- Sync output: `~/Library/Logs/studybuddy-crm-sync.log` and `…studybuddy-crm-sync.err.log`
- Proxy output: `/tmp/studybuddy-crm-proxy.log`

Secrets (the API key, the database password) are never written to these logs:
the key lives only in its file and the Authorization header, and the database
URL is redacted from every message.
```
