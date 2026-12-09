"""The sweep refuses to start while another sweep is running.

Two sweeps on one calendar rate-limit each other and interleave one log. The
lock is a directory (mkdir is atomic) holding the owner's pid.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "sweep.py"


def test_a_second_sweep_refuses_to_start_while_one_holds_the_lock(tmp_path):
    lock = tmp_path / "sweep.lock"
    lock.mkdir()
    (lock / "pid").write_text(str(os.getpid()))   # this process: alive
    log = tmp_path / "log"
    rc = subprocess.run([sys.executable, str(SCRIPT)], env={
        **os.environ, "STUDYBUDDY_SWEEP_LOCK": str(lock), "STUDYBUDDY_SWEEP_LOG": str(log),
    }).returncode
    assert rc == 75, "EX_TEMPFAIL: another sweep owns the calendar right now"
    assert "another sweep is running" in log.read_text()
    assert (lock / "pid").read_text() == str(os.getpid()), \
        "the refused run must not touch the other run's lock"
