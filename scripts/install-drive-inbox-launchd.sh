#!/bin/sh
# Install (or --remove) the 'drive-inbox' scheduled job. Since 2026-09-07 the plist is
# written by scripts/install_schedule.py, which also knows Task Scheduler on
# Windows; this wrapper keeps the old name working.
REPO="$(cd "$(dirname "$0")/.." && pwd)"
[ -x "$REPO/.venv/bin/python" ] || { echo "MISSING .venv/bin/python -- cannot run. See README/DECISIONS for setup." >&2; exit 78; }
exec "$REPO/.venv/bin/python" "$REPO/scripts/install_schedule.py" drive-inbox "$@"
