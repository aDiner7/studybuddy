"""Pull and transcribe new recordings, then say which weeks need notes.

Fired by the Drive-inbox poll on every platform, and by the iCloud folder
watcher on a Mac. Both fire when there may be nothing to do, so this must
be cheap and idempotent: transcribe_lectures.py keeps its own done-list.
Was scripts/run-recording-watch.sh; Python so Task Scheduler runs the same file.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import venv_python  # noqa: E402

LOG = ROOT / "data" / "cache" / "recording-watch.log"
# iCloud writes a file in pieces. Settle first, or ffprobe reads a partial
# file and reports a duration that places the lecture at the wrong time.
SETTLE_SECONDS = int(os.environ.get("STUDYBUDDY_RECORDING_SETTLE", "20"))


def main() -> int:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as log:
        print(f"--- {datetime.now():%Y-%m-%d %H:%M:%S} watch fired", file=log, flush=True)
        time.sleep(SETTLE_SECONDS)
        for script, label in (("transcribe_lectures.py", "transcribe"),
                              ("pending_notes.py", "pending-notes")):
            rc = subprocess.run(
                [str(venv_python(ROOT)), str(ROOT / "scripts" / script)],
                cwd=ROOT, stdout=log, stderr=subprocess.STDOUT,
                env={**os.environ, "PYTHONPATH": "src", "PYTHONUTF8": "1"}).returncode
            print(f"  {label} exit {rc}", file=log, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
