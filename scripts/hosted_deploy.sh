#!/usr/bin/env bash
# First deploy of the hosted product to Fly.io (decision 2026-09-07). Idempotent
# where Fly allows: re-running redeploys and re-sets secrets from the same
# .env.hosted. Prerequisites, all Ari's: `fly auth login`; a Google OAuth WEB
# client with the two redirect URIs below; ANTHROPIC_API_KEY; .env.hosted
# holding STUDYBUDDY_GOOGLE_CLIENT_ID, STUDYBUDDY_GOOGLE_CLIENT_SECRET, ANTHROPIC_API_KEY
# and optionally SENTRY_DSN. See docs/hosted-deploy.md.
set -euo pipefail
cd "$(dirname "$0")/.."
APP=${APP:-studybuddy-school}
REGION=${REGION:-ewr}
ENV_FILE=${ENV_FILE:-.env.hosted}
DOMAIN=${DOMAIN:-}            # e.g. app.studybuddy.school; empty keeps $APP.fly.dev
BASE_URL=${DOMAIN:+https://$DOMAIN}
BASE_URL=${BASE_URL:-https://$APP.fly.dev}

[ -f "$ENV_FILE" ] || { echo "missing $ENV_FILE (see docs/hosted-deploy.md)"; exit 1; }
set -a; . "$ENV_FILE"; set +a
: "${STUDYBUDDY_GOOGLE_CLIENT_ID:?}" "${STUDYBUDDY_GOOGLE_CLIENT_SECRET:?}" "${ANTHROPIC_API_KEY:?}"

fly auth whoami >/dev/null 2>&1 || { echo "run: fly auth login"; exit 1; }

# Secrets are blanked, never whole lines: an error such as "password
# authentication failed" must still reach the operator (Codex pass I). The
# password in any connection URL, and any "Password: ..." value, become ***.
# sed exits 0, so pipefail still reports fly's own failure.
redact() { sed -E 's#(postgres(ql)?://[^:/@[:space:]]+:)[^@[:space:]]+@#\1***@#g; s/([Pp]assword[[:space:]]*[:=][[:space:]]*).*/\1***/'; }
# The list is a table with a leading space; match the name column exactly.
if ! fly apps list 2>/dev/null | awk '{print $1}' | grep -qx "$APP"; then
  fly apps create "$APP" --org "${ORG:-personal}"
fi
if ! fly postgres list 2>/dev/null | awk '{print $1}' | grep -qx "$APP-db"; then
  # `fly postgres create` prints the cluster's superuser password and a
  # credential-bearing connection string once; neither may reach a terminal
  # transcript or a deploy log (Codex pass G). The app never uses them.
  fly postgres create --name "$APP-db" --region "$REGION" --initial-cluster-size 1 \
      --vm-size shared-cpu-1x --volume-size 3 --org "${ORG:-personal}" 2>&1 | redact
  fly postgres attach "$APP-db" --app "$APP" 2>&1 | redact     # sets DATABASE_URL on the app
fi

# Secrets set once and kept: the encryption key, the CSRF secret, the app role's
# password. A re-run keeps the ones already there.
existing=$(fly secrets list --app "$APP" 2>/dev/null | awk 'NR>1{print $1}')
gen() { python3 -c "import secrets,base64,sys; print(base64.b64encode(secrets.token_bytes(32)).decode() if sys.argv[1]=='b64' else secrets.token_urlsafe(32))" "$1"; }
declare -a set_args=()
grep -q '^STUDYBUDDY_MASTER_KEYS$'      <<<"$existing" || set_args+=("STUDYBUDDY_MASTER_KEYS=k1:$(gen b64)")
grep -q '^STUDYBUDDY_CSRF_SECRET$'      <<<"$existing" || set_args+=("STUDYBUDDY_CSRF_SECRET=$(gen url)")
grep -q '^STUDYBUDDY_APP_ROLE_PASSWORD$' <<<"$existing" || set_args+=("STUDYBUDDY_APP_ROLE_PASSWORD=$(gen url)")
grep -q '^STUDYBUDDY_BILLING_ROLE_PASSWORD$' <<<"$existing" || set_args+=("STUDYBUDDY_BILLING_ROLE_PASSWORD=$(gen url)")
set_args+=("STUDYBUDDY_GOOGLE_CLIENT_ID=$STUDYBUDDY_GOOGLE_CLIENT_ID" "STUDYBUDDY_GOOGLE_CLIENT_SECRET=$STUDYBUDDY_GOOGLE_CLIENT_SECRET"
           "ANTHROPIC_API_KEY=$ANTHROPIC_API_KEY")
[ -n "${SENTRY_DSN:-}" ] && set_args+=("SENTRY_DSN=$SENTRY_DSN")
printf '%s\n' "${set_args[@]}" | fly secrets import --app "$APP" --stage

# The two database URLs: migrations as the attached (owner) user, the app as
# studybuddy_app_login, created by the release command from STUDYBUDDY_APP_ROLE_PASSWORD.
# Nothing runs before the first deploy, so nothing can be read back from a
# machine then: the owner password is reset on the cluster itself and the
# role passwords are minted here. Later runs read all three from the app.
# Credentials never appear on a command line, local or remote (Codex pass F):
# Python reads them from its environment, `fly secrets import` reads them from
# stdin, and the owner password is set as a SCRAM verifier computed here, so
# the SQL that reaches Postgres (and any statement log) carries no plaintext.
role_url() { ROLE="$1" PW="$2" DB_URL="$db_url" python3 - <<'PY'
import os
from urllib.parse import urlsplit, urlunsplit, quote
u = urlsplit(os.environ["DB_URL"]); host = u.hostname + (f":{u.port}" if u.port else "")
print(urlunsplit((u.scheme, f"{os.environ['ROLE']}:{quote(os.environ['PW'], safe='')}@{host}", u.path, u.query, "")))
PY
}
scram_verifier() { PW="$1" python3 - <<'PY'
import base64, hashlib, hmac, os
pw = os.environ["PW"].encode(); salt = os.urandom(16); rounds = 4096
salted = hashlib.pbkdf2_hmac("sha256", pw, salt, rounds)
client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
stored = hashlib.sha256(client_key).digest()
server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
b64 = lambda b: base64.b64encode(b).decode()
print(f"SCRAM-SHA-256${rounds}:{b64(salt)}${b64(stored)}:{b64(server_key)}")
PY
}
stage_secrets() { fly secrets import --app "$APP" --stage; }   # NAME=VALUE lines on stdin
machines=$(fly machines list --app "$APP" --json 2>/dev/null | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))')
if [ "${machines:-0}" -gt 0 ]; then
  db_url=$(fly ssh console --app "$APP" -C 'printenv STUDYBUDDY_MIGRATION_DATABASE_URL')
  app_pw=$(fly ssh console --app "$APP" -C 'printenv STUDYBUDDY_APP_ROLE_PASSWORD')
  billing_pw=$(fly ssh console --app "$APP" -C 'printenv STUDYBUDDY_BILLING_ROLE_PASSWORD')
else
  echo "first deploy: minting the database passwords"
  pg_machine=$(fly machines list --app "$APP-db" --json | python3 -c 'import json,sys; print(json.load(sys.stdin)[0]["id"])')
  fly machines start "$pg_machine" --app "$APP-db" >/dev/null 2>&1 || true
  sleep 10
  db_user=$(echo "$APP" | tr '-' '_'); db_pw=$(gen url); app_pw=$(gen url); billing_pw=$(gen url)
  printf "ALTER USER %s PASSWORD '%s';\n" "$db_user" "$(scram_verifier "$db_pw")" \
    | fly ssh console --app "$APP-db" -C "psql -p 5433 -U postgres -q" >/dev/null
  db_url="postgres://$db_user:$(PW="$db_pw" python3 -c 'import os,urllib.parse; print(urllib.parse.quote(os.environ["PW"], safe=""))')@$APP-db.flycast:5432/$db_user"
  printf 'DATABASE_URL=%s\nSTUDYBUDDY_APP_ROLE_PASSWORD=%s\nSTUDYBUDDY_BILLING_ROLE_PASSWORD=%s\n' "$db_url" "$app_pw" "$billing_pw" | stage_secrets
fi
app_url=$(role_url studybuddy_app_login "$app_pw")
billing_url=$(role_url studybuddy_billing_login "$billing_pw")
printf 'STUDYBUDDY_MIGRATION_DATABASE_URL=%s\nSTUDYBUDDY_DATABASE_URL=%s\nSTUDYBUDDY_BILLING_DATABASE_URL=%s\nSTUDYBUDDY_BASE_URL=%s\n' \
  "$db_url" "$app_url" "$billing_url" "$BASE_URL" | stage_secrets
if [ -n "$DOMAIN" ]; then
  # The certificate is issued once the DNS below points here; `fly certs
  # check` reports it. The fly.dev name keeps working beside it.
  fly certs list --app "$APP" 2>/dev/null | grep -q "$DOMAIN" || fly certs add --app "$APP" "$DOMAIN"
  echo "DNS for $DOMAIN (at your registrar), then: fly certs check --app $APP $DOMAIN"
  fly certs show --app "$APP" "$DOMAIN" | sed -n '/DNS/,$p' || true
fi
fly deploy --app "$APP" --remote-only
curl -fsS "$BASE_URL/health" && echo " health ok" || echo " health not yet reachable at $BASE_URL (DNS or certificate pending)"
echo "The Google OAuth web client needs these redirect URIs:"
echo "  $BASE_URL/auth/google/callback"
echo "  $BASE_URL/google/callback"
