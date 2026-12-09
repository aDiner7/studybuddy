"""The Google Drive recording inbox: authorise it, or see what is waiting.

    PYTHONPATH=src python scripts/drive_inbox.py --authorise   # browser, once
    PYTHONPATH=src python scripts/drive_inbox.py --list        # what is there
    PYTHONPATH=src python scripts/drive_inbox.py               # pull new files

Pulling also happens inside every transcribe_lectures.py run; this entry
point exists for the first-time grant and for looking without transcribing.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from studybuddy.drive import drive_service                              # noqa: E402
from studybuddy.drive_inbox import (                                    # noqa: E402
    INBOX_FOLDER, INBOX_SCOPES, inbox_folder, list_inbox, pull_inbox,
    token_has_readonly,
)
from studybuddy.drive import ROOT_FOLDER                                # noqa: E402


def main() -> int:
    token = Path(os.getenv("GOOGLE_DRIVE_TOKEN_PATH", "./token-drive.json"))
    if "--authorise" in sys.argv:
        if token.exists():
            # The consent flow only runs when no token exists. Keep the old
            # grant beside it rather than deleting it, in case the browser
            # step is abandoned halfway.
            token.rename(token.with_suffix(".json.bak"))
            print(f"moved the old grant to {token.with_suffix('.json.bak')}")
        service = drive_service(INBOX_SCOPES)
        # Create the inbox now, so it is there to pick in the phone's save
        # sheet BEFORE the first recording. Without this the first save has
        # nowhere to go and the user invents a folder the poll never reads.
        inbox_folder(service)
        print(f"authorised; {ROOT_FOLDER}/{INBOX_FOLDER} exists and is readable")
        return 0
    if not token_has_readonly(token):
        print("not authorised for reading -- run with --authorise first")
        return 1
    service = drive_service(INBOX_SCOPES)
    if "--list" in sys.argv:
        files = list_inbox(service, inbox_folder(service))
        for f in files:
            print(f"  {f['modifiedTime']}  {f['name']}  ({int(f.get('size', 0)) // 1024} KB)")
        print(f"{len(files)} file(s) in {ROOT_FOLDER}/{INBOX_FOLDER}")
        return 0
    fetched = pull_inbox(service)
    print(f"{len(fetched)} new file(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
