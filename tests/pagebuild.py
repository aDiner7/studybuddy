"""Build the dashboard into a file of the test's own.

Every test that builds the page and reads it back once wrote and read the
one tracked path, data/cache/dashboard.html. Two such tests in one run never
collide, but two RUNS do -- a second session's suite rebuilt the file under a
test here, and the row it had just baked was gone -- so each build now goes
to a path the caller owns, via the generator's DASHBOARD_OUT override.
"""
from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BUILD_ENV = {"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"}

# Reuse, when a caller asks for it: a build fetches live from Canvas, about
# 8 s, and dozens of live-render tests build the very same page
# (00-inbox/2026-09-24-measure-then-ratchet-plan.md, A2). A reused page must
# be one a fresh build would have made, so the key carries the local inputs
# the build reads: what each path in its environment holds, every file under
# data/ (by size and mtime), and the minute it was built in (the build reads
# the clock; class times are whole minutes). Live Canvas and .env are not in
# it: reuse is a snapshot, which is why a caller has to ask for it.
DATA = ROOT / "data"
_BUILT: dict[frozenset, str] = {}


def _contents(p: Path) -> str:
    """What a file or folder holds, by content and name within it."""
    files = sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else [p]
    return hashlib.sha256(b"".join(str(f.relative_to(p) if p.is_dir() else "").encode() + f.read_bytes()
                                   for f in files)).hexdigest()


def _minute() -> str:
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _key(env: dict) -> frozenset:
    parts = {("minute", _minute())}
    for k, v in env.items():
        p = Path(v) if Path(v).is_absolute() else ROOT / v     # the build runs in ROOT
        # A missing path is keyed as missing, not by name: each test points at
        # its own no-drafts file, and those all build the same page.
        parts.add((k, _contents(p) if p.exists() else "missing" if Path(v).is_absolute() else v))
    parts.add(("data", hashlib.sha256("".join(
        f"{f}:{f.stat().st_size}:{f.stat().st_mtime_ns}" for f in sorted(DATA.rglob("*")) if f.is_file()
    ).encode()).hexdigest()))
    return frozenset(parts)


def build_page(out: Path, env: dict | None = None, reuse: bool = False) -> str:
    """Build the page into `out` with the generator's environment plus `env`
    and return its text. With `reuse`, an identical earlier build is copied."""
    key = _key(env or {}) if reuse else None
    if key is None or key not in _BUILT:
        # `out` last, so no caller's env can point the build somewhere else.
        subprocess.run([sys.executable, "scripts/build_dashboard.py"], cwd=ROOT,
                       env={**BUILD_ENV, **(env or {}), "DASHBOARD_OUT": str(out)},
                       capture_output=True, check=True)
        if key is None:
            return out.read_text()
        _BUILT[key] = out.read_text()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_BUILT[key])
    return _BUILT[key]
