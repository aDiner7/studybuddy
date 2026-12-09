"""Report what changed in Canvas since the last run.

    PYTHONPATH=src python scripts/canvas_watch.py           # report + save state
    PYTHONPATH=src python scripts/canvas_watch.py --dry-run # report, do not save

Exit codes: 0 = no changes, 10 = changes found, 1 = error. launchd logs the
output; --notify also raises a desktop notification, because a change that only
lands in a log file is a change I will not see.
"""
from __future__ import annotations

import sys

from studybuddy.platform import notify
from studybuddy.canvas_client import CanvasClient
from studybuddy.watch import build_state, diff_state, load_state, save_state




def main() -> int:
    try:
        client = CanvasClient()
        new_state = build_state(client)
    except Exception as exc:                      # noqa: BLE001 - report, don't crash the job
        print(f"canvas watch FAILED: {type(exc).__name__}: {exc}")
        return 1

    changes = diff_state(load_state(), new_state)

    if not changes:
        print("no changes")
    for line in changes:
        print(f"  {line}")

    if "--dry-run" not in sys.argv:
        save_state(new_state)

    actionable = changes and "Baseline recorded" not in changes[0]
    if actionable and "--notify" in sys.argv:
        notify("Canvas Agent", changes[0] if len(changes) == 1
               else f"{len(changes)} changes in Canvas")
    return 10 if actionable else 0


if __name__ == "__main__":
    raise SystemExit(main())
