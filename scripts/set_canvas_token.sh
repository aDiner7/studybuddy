#!/bin/sh
# Save a Canvas token into .env, typed blind, proved first.
# Since 2026-09-07 the logic lives in scripts/set_canvas_token.py so the same file runs on
# Windows; this wrapper keeps the old name working for anything that calls it.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -x "$REPO/.venv/bin/python" ] || { echo "MISSING .venv/bin/python -- cannot run. See README/DECISIONS for setup." >&2; exit 78; }
exec "$REPO/.venv/bin/python" "$REPO/scripts/set_canvas_token.py" "$@"
