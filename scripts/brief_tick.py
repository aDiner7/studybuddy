"""One tick of the pre-class brief, for the scheduler to fire every few minutes.

Only the interesting runs are logged. This fires every 5 minutes all day; a
line per run would bury the briefs in "no class starting soon". Was
scripts/run-pre-class-brief.sh; Python so Task Scheduler runs the same file.
"""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.platform import venv_python  # noqa: E402

LOG = ROOT / "data" / "cache" / "brief.log"


def main() -> int:
    done = subprocess.run(
        [str(venv_python(ROOT)), str(ROOT / "scripts" / "pre_class_brief.py")],
        cwd=ROOT, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": "src", "PYTHONUTF8": "1"})
    if done.returncode != 0:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as log:
            when = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
            log.write(f"=== {when} (rc {done.returncode}) ===\n")
            log.write(done.stdout + done.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
