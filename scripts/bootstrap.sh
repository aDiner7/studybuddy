#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

# pyproject requires >=3.11; macOS system python3 is 3.9.6, so do not use it.
# Windows: run `python scripts/bootstrap.py` (or `py -3.12 scripts/bootstrap.py`) instead.
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  for candidate in python3.12 python3.11 python3.13 python3.14 python3; do
    if command -v "$candidate" >/dev/null 2>&1 &&
       "$candidate" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)'; then
      PY="$candidate"
      break
    fi
  done
fi
if [ -z "$PY" ]; then
  echo "No Python >=3.11 found. Install one (brew install python@3.12) or set PYTHON=." >&2
  exit 1
fi
exec "$PY" scripts/bootstrap.py
