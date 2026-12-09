#!/bin/sh
# One tick of the pre-class brief.
# Since 2026-09-07 the logic lives in scripts/brief_tick.py so the same file runs on
# Windows; this wrapper keeps the old name working for anything that calls it.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -x "$REPO/.venv/bin/python" ] || { echo "MISSING .venv/bin/python -- cannot run. See README/DECISIONS for setup." >&2; exit 78; }
exec "$REPO/.venv/bin/python" "$REPO/scripts/brief_tick.py" "$@"
