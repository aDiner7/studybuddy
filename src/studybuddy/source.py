"""Check a drafted source file: syntax, then the instructor's tests, capped.

Decision 2026-09-07. The file itself costs about what an essay draft costs;
a fix loop that re-reads the file and the test output every round is the
one way code homework gets expensive, and it spends from the student's own
plan. So the runner counts on disk, beside the brief, and refuses the
fourth run. A new session does not get a fresh three; the count is per
assignment for the semester, by design.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

try:                                    # Unix. Windows has msvcrt instead.
    import fcntl
except ImportError:                     # pragma: no cover
    fcntl = None
    import msvcrt

RUN_CAP = 3


class RunCapReached(RuntimeError):
    """The assignment has had its runs; the drafter stops here."""


class UnsafeName(ValueError):
    """A handed-in filename that is not a bare filename."""


_SAFE_NAME = re.compile(r"^[\w\-. ]+$")
# Names the runner itself relies on: a draft copied in as pytest.py would
# be what `python -m pytest` imports from the scratch directory.
_RESERVED_STEMS = {"pytest", "_pytest", "conftest", "setup"}


def safe_name(name: str) -> str:
    """`name` when it is a bare filename, else UnsafeName.

    The name comes out of the brief, and the brief embeds the assignment
    prompt, which Canvas holds and the instructor (or anyone editing the
    course) wrote. A line in it shaped like the Source name field would
    otherwise reach shutil.copy as a path.
    """
    name = str(name or "").strip()
    if not name or Path(name).name != name or not _SAFE_NAME.match(name) \
            or name in (".", ".."):
        raise UnsafeName(f"not a bare filename: {name!r}")
    stem = Path(name).stem.lower()
    if stem in _RESERVED_STEMS or stem.startswith("test_"):
        raise UnsafeName(f"reserved by the runner: {name!r}")
    return name


def fallback_name(title: str, ext: str) -> str:
    """A safe upload name from a brief title, for when the brief names none.

    `COM-1300-101: Homework 1 / part A` becomes `COM-1300-101 Homework 1
    part A.py`; every character outside the safe set is dropped.
    """
    stem = re.sub(r"[^\w\- ]+", " ", title).strip()
    stem = re.sub(r"\s+", " ", stem) or "draft"
    try:
        return safe_name(f"{stem}.{ext}")
    except UnsafeName:              # a title that is itself a reserved word
        return f"draft.{ext}"


def _runs_file(draft: Path) -> Path:
    return draft.with_suffix(".runs.json")


def _read_runs(f: Path) -> int:
    """The count on disk. A file that cannot be read is treated as the cap
    reached, not as zero: fail closed, since a torn write must not hand
    out a fresh three."""
    if not f.exists():
        return 0
    try:
        return int(json.loads(f.read_text())["runs"])
    except (ValueError, KeyError, TypeError, OSError):
        return RUN_CAP


def runs_so_far(draft: Path) -> int:
    return _read_runs(_runs_file(Path(draft)))


@contextmanager
def _locked(f: Path):
    """Exclusive lock on the counter's sibling .lock file."""
    lock = f.with_suffix(".lock")
    with open(lock, "w") as handle:
        if fcntl:
            fcntl.flock(handle, fcntl.LOCK_EX)
        else:                                       # pragma: no cover
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        try:
            yield
        finally:
            if fcntl:
                fcntl.flock(handle, fcntl.LOCK_UN)
            else:                                   # pragma: no cover
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)


def _reserve_run(draft: Path) -> int:
    """Take one of the runs BEFORE anything executes, under a lock.

    The count is written first and the tests run second, so an interrupted
    run is counted, and two callers cannot both read 2 and both run.
    Returns the run number just taken (1-based).
    """
    f = _runs_file(draft)
    with _locked(f):
        done = _read_runs(f)
        if done >= RUN_CAP:
            raise RunCapReached(
                f"{draft.name} has had its {RUN_CAP} test runs; stop here and "
                "put the last output under Check these before submitting")
        _write_runs(f, {"runs": done + 1, "cap": RUN_CAP,
                        "last_passed": None, "last_output": "(running)"})
        return done + 1


def _record_result(draft: Path, passed: bool, output: str) -> None:
    """Write the outcome without moving the count backwards.

    Under the same lock, and keeping whichever count is higher: a run that
    reserved 1 and finished after a run that reserved 3 must not write 1
    back and hand out a fourth.
    """
    f = _runs_file(draft)
    with _locked(f):
        _write_runs(f, {"runs": max(_read_runs(f), 1), "cap": RUN_CAP,
                        "last_passed": passed, "last_output": output[-4000:]})


def _write_runs(f: Path, data: dict) -> None:
    fd, tmp = tempfile.mkstemp(dir=f.parent, prefix=f.name, suffix=".tmp")
    with open(fd, "w") as out:
        out.write(json.dumps(data, indent=2) + "\n")
    Path(tmp).replace(f)


# Compilers looked up on PATH at call time; none are installed by ONBOARD.
_CHECKERS = {
    "java": (["javac", "-d", "{tmp}"], "javac"),
    "c": (["cc", "-fsyntax-only"], "cc"),
    "cpp": (["c++", "-fsyntax-only"], "c++"),
    "js": (["node", "--check"], "node"),
}


def syntax_check(path: Path, name: str = "") -> str:
    """"" when the file compiles, else a message naming the problem.

    Python is compiled in memory: `ast.parse` alone accepts a module-level
    `return`, and nothing is written to __pycache__. The others use the
    compiler when it is on PATH, on a scratch copy under `name` -- javac
    insists that `public class Hw1` live in Hw1.java, and the file on disk
    is named after the assignment -- and say "not checked" when the
    compiler is absent, rather than passing silently.
    """
    path = Path(path)
    ext = path.suffix.lstrip(".").lower()
    if ext == "py":
        try:
            compile(path.read_text(), path.name, "exec")
        except SyntaxError as exc:
            return f"line {exc.lineno}: {exc.msg}"
        return ""
    if ext not in _CHECKERS:
        return f"{path.name}: {ext} is not checked"
    argv, binary = _CHECKERS[ext]
    if not shutil.which(binary):
        return f"{path.name}: not checked, no {binary} on PATH"
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / (safe_name(name) if name else path.name)
        shutil.copy(path, target)
        try:
            proc = subprocess.run([a.format(tmp=tmp) for a in argv] + [str(target)],
                                  cwd=tmp, capture_output=True, text=True,
                                  timeout=120)
        except subprocess.TimeoutExpired:
            return f"{path.name}: {binary} did not finish within 120s"
    if proc.returncode == 0:
        return ""
    return (proc.stderr or proc.stdout).strip()[-2000:]


_IMPORT = re.compile(r"^\s*(?:from\s+(\w+)\s+import|import\s+(\w+))", re.M)


def imported_module(tests: Path) -> str:
    """The first module the test file imports that is not a library.

    `from hw1 import add` names the file under test. Used when the brief
    carries no Source name, so the draft can still be copied in under the
    name the tests expect rather than burning every run on an import error.
    The whole standard library is excluded, plus pytest, numpy and pandas;
    `from X import` lines are preferred over bare imports, since a bare
    `import numpy` is nearly always a library. A heuristic: an unlisted
    third-party import that comes first can still be picked.
    """
    skip = set(sys.stdlib_module_names) | {"pytest", "numpy", "pandas"}
    text = tests.read_text()
    froms = [m.group(1) for m in _IMPORT.finditer(text) if m.group(1)]
    bares = [m.group(2) for m in _IMPORT.finditer(text) if m.group(2)]
    for name in froms + bares:
        if name not in skip:
            try:
                return safe_name(name + ".py")
            except UnsafeName:      # `from conftest import add`
                return ""
    return ""


def run_tests(draft: Path, tests: Path, name: str,
              timeout: int = 120) -> tuple[bool, str]:
    """Run the instructor's tests against the draft. (passed, output).

    The draft is copied into a scratch directory under `name` -- the file
    the tests import, `hw1.py` for `from hw1 import add` -- with the tests
    beside it, so the module name matches and nothing is written into the
    drafts directory. With no name given, the one the tests import is
    used; with neither, nothing runs and no run is spent. Only Python tests
    are run; anything else comes back as not run, without spending a run.

    The run is RESERVED on disk before pytest starts (see _reserve_run),
    and pytest runs with its environment overrides cleared and an empty
    config bound to the scratch directory, so an inherited PYTEST_ADDOPTS
    or a conftest above the scratch cannot turn a run into a no-op that
    reports success.

    This executes the instructor's test file and the draft as programs,
    with the student's own privileges. That is a trust decision, recorded
    in the 2026-09-07 decision: the file came from the course's own Canvas
    page, the same place the starter code the student would run by hand
    comes from. It is not a sandbox and does not claim to be one.
    """
    draft, tests = Path(draft), Path(tests)
    if tests.suffix.lower() != ".py":
        return False, (f"{tests.name}: {tests.suffix} tests are not run; "
                       "check by hand")
    name = safe_name(name) if name else imported_module(tests)
    if not name:
        return False, (f"{tests.name}: cannot tell what file the tests import, "
                       "so they were not run; name it under Source name in "
                       "the brief")
    _reserve_run(draft)
    with tempfile.TemporaryDirectory() as tmp:
        scratch = Path(tmp)
        shutil.copy(draft, scratch / name)
        test_name = "test_" + Path(name).stem + ".py"
        shutil.copy(tests, scratch / test_name)
        (scratch / "pytest.ini").write_text("[pytest]\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
        # Installed plugins stay out too: an autoloaded plugin can change
        # what "exit 0" means.
        env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                 "-c", "pytest.ini", "--rootdir", ".", test_name],
                cwd=scratch, env=env, capture_output=True, text=True,
                timeout=timeout)
            output = (proc.stdout + proc.stderr).strip()
            passed = proc.returncode == 0
        except subprocess.TimeoutExpired:
            output, passed = f"tests did not finish within {timeout}s", False
    _record_result(draft, passed, output)
    return passed, output
