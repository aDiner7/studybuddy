#!/bin/sh
# The two Google sign-ins: calendar, then school mail.
# Since 2026-09-07 the logic lives in scripts/connect_google.py so the same file runs on
# Windows; this wrapper keeps the old name working for anything that calls it.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -x "$REPO/.venv/bin/python" ] || { echo "MISSING .venv/bin/python -- cannot run. See README/DECISIONS for setup." >&2; exit 78; }
exec "$REPO/.venv/bin/python" "$REPO/scripts/connect_google.py" "$@"
