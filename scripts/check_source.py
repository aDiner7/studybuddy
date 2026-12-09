#!/usr/bin/env python3
"""Check a drafted source file before it is uploaded.

    PYTHONPATH=src python scripts/check_source.py COM-1300-101-559999

Syntax-checks data/drafts/<stem>.<ext> and, when the instructor's tests were
downloaded beside it as <stem>.tests.*, runs them under the name the brief
says the file is handed in as. At most three runs per assignment, counted
in <stem>.runs.json; the fourth is refused (decision 2026-09-07).

Exit 0 = clean, 1 = syntax error, 2 = tests failed, 3 = cap reached,
4 = nothing to check.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from studybuddy.homework import SOURCE_EXTENSIONS, brief_fields  # noqa: E402
from studybuddy.source import (RUN_CAP, RunCapReached, UnsafeName,  # noqa: E402
                          run_tests, runs_so_far, safe_name, syntax_check)

DRAFT_DIR = ROOT / "data" / "drafts"


def find_draft(stem: str) -> Path | None:
    for ext in SOURCE_EXTENSIONS:
        candidate = DRAFT_DIR / f"{stem}.{ext}"
        if candidate.exists():
            return candidate
    return None


def find_tests(stem: str) -> Path | None:
    # The Python one first: it is the only one that is run.
    found = sorted(DRAFT_DIR.glob(f"{stem}.tests.*"),
                   key=lambda f: (f.suffix != ".py", f.name))
    return found[0] if found else None


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 4
    stem = argv[0].removesuffix(".md")
    draft = find_draft(stem)
    if not draft:
        print(f"no source file beside {stem}.md -- write <stem>.<ext> first")
        return 4

    brief = DRAFT_DIR / f"{stem}.md"
    name = brief_fields(brief.read_text()).get("Source name", "") if brief.exists() else ""
    if name:
        try:
            name = safe_name(name)
        except UnsafeName as exc:
            print(f"Source name in the brief is {exc}; ignoring it")
            name = ""

    problem = syntax_check(draft, name)
    if problem:
        print(f"{draft.name}: {problem}")
        if "not checked" not in problem:
            return 1
    else:
        print(f"{draft.name}: syntax ok")

    tests = find_tests(stem)
    if not tests:
        print("no instructor tests beside the brief; nothing to run")
        return 0
    try:
        passed, output = run_tests(draft, tests, name)
    except RunCapReached as exc:
        print(str(exc))
        return 3
    print(output)
    print(f"run {runs_so_far(draft)} of {RUN_CAP}: {'passed' if passed else 'FAILED'}")
    return 0 if passed else 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
