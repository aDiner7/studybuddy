"""Renew the Canvas token when it has a week or less to live.

    PYTHONPATH=src python scripts/rotate_token.py

Runs first in the daily sweep so every later stage uses the fresh token.
Exit 0 when the token is fine or was renewed; 1 when renewal failed, in
which case .env is untouched and the sweep continues on the old token.
"""
from __future__ import annotations

import sys

from studybuddy.config import REPO_ROOT, ConfigError, Settings
from studybuddy.token_rotation import requests_http, rotate


def main() -> int:
    try:
        settings = Settings.load()
    except ConfigError as exc:
        print(f"WARNING: canvas token rotation skipped: {exc}")
        return 1
    return rotate(requests_http, settings, REPO_ROOT / ".env",
                  status_path=REPO_ROOT / "data" / "cache" / "canvas-token.json")


if __name__ == "__main__":
    sys.exit(main())
