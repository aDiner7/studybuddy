"""Checking a drafted source file: syntax, then the instructor's tests, capped.

The cap is the point (decision 2026-09-07): a fix loop that re-reads the file
and the output every round is the one way code homework gets expensive, and
it spends from the student's own plan.
"""
import sys

import pytest

from studybuddy.source import (RUN_CAP, RunCapReached, UnsafeName, fallback_name,
                          imported_module, run_tests, runs_so_far, safe_name,
                          syntax_check)

GOOD = "def add(a, b):\n    return a + b\n"
BAD = "def add(a, b)\n    return a + b\n"
TESTS = "from hw1 import add\n\ndef test_add():\n    assert add(2, 2) == 4\n"


def test_valid_python_passes_the_syntax_check(tmp_path):
    f = tmp_path / "x.py"; f.write_text(GOOD)
    assert syntax_check(f) == ""


def test_a_syntax_error_names_the_line(tmp_path):
    f = tmp_path / "x.py"; f.write_text(BAD)
    msg = syntax_check(f)
    assert "line 1" in msg


def test_an_unchecked_language_says_so_rather_than_passing_silently(tmp_path, monkeypatch):
    import shutil
    monkeypatch.setattr(shutil, "which", lambda name: None)
    f = tmp_path / "x.java"; f.write_text("class X {")
    assert "not checked" in syntax_check(f)


def test_the_draft_is_run_under_the_name_the_tests_import(tmp_path):
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    ok, out = run_tests(draft, tests, "hw1.py")
    assert ok
    assert "1 passed" in out


def test_a_failing_test_comes_back_with_its_output(tmp_path):
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD.replace("a + b", "a - b"))
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    ok, out = run_tests(draft, tests, "hw1.py")
    assert not ok
    assert "assert" in out


def test_the_fourth_run_is_refused_and_the_count_survives_on_disk(tmp_path):
    """Kept beside the brief, not in memory: a new session must not get a
    fresh three."""
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    for _ in range(RUN_CAP):
        run_tests(draft, tests, "hw1.py")
    assert runs_so_far(draft) == RUN_CAP
    with pytest.raises(RunCapReached) as err:
        run_tests(draft, tests, "hw1.py")
    assert str(RUN_CAP) in str(err.value)


def test_non_python_tests_are_not_run(tmp_path):
    draft = tmp_path / "COM-1300-101-1.java"; draft.write_text("class Hw1 {}")
    tests = tmp_path / "COM-1300-101-1.tests.java"; tests.write_text("class Hw1Test {}")
    ok, out = run_tests(draft, tests, "Hw1.java")
    assert not ok
    assert "not run" in out
    assert runs_so_far(draft) == 0


def test_with_no_name_the_module_the_tests_import_is_used(tmp_path):
    """A prompt that names no file must not burn three runs on
    ModuleNotFoundError."""
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    assert imported_module(tests) == "hw1.py"
    ok, out = run_tests(draft, tests, "")
    assert ok, out


def test_library_imports_are_not_mistaken_for_the_module_under_test(tmp_path):
    tests = tmp_path / "t.py"
    tests.write_text("import pytest\nfrom math import sqrt\nfrom hw1 import add\n")
    assert imported_module(tests) == "hw1.py"


def test_a_library_imported_first_does_not_become_the_module(tmp_path):
    tests = tmp_path / "t.py"
    tests.write_text("import numpy as np\nfrom hw1 import add\n")
    assert imported_module(tests) == "hw1.py"


def test_with_nothing_to_go_on_no_run_is_spent(tmp_path):
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text("def test_x():\n    assert True\n")
    ok, out = run_tests(draft, tests, "")
    assert not ok and "not run" in out
    assert runs_so_far(draft) == 0


def test_the_syntax_check_leaves_no_pycache_behind(tmp_path):
    f = tmp_path / "x.py"; f.write_text(GOOD)
    syntax_check(f)
    assert not (tmp_path / "__pycache__").exists()


# ------------------------------------------------ the Codex pass of 2026-09-07

def test_a_name_that_is_a_path_is_refused_before_anything_is_copied(tmp_path):
    """The brief embeds the Canvas prompt; a line in it shaped like the
    Source name field must not reach shutil.copy as a path."""
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    for bad in ("/tmp/target.py", "../x.py", "a/b.py", ".."):
        with pytest.raises(UnsafeName):
            run_tests(draft, tests, bad)
    assert runs_so_far(draft) == 0
    assert safe_name("hw1.py") == "hw1.py"


def test_an_interrupted_run_still_counts(tmp_path, monkeypatch):
    """Reserved before pytest starts: a crash mid-run is a run."""
    import subprocess
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)

    def boom(*a, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(subprocess, "run", boom)
    with pytest.raises(KeyboardInterrupt):
        run_tests(draft, tests, "hw1.py")
    assert runs_so_far(draft) == 1


def test_a_counter_that_cannot_be_read_fails_closed(tmp_path):
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    (tmp_path / "COM-1300-101-1.runs.json").write_text("{not json")
    with pytest.raises(RunCapReached):
        run_tests(draft, tests, "hw1.py")


def test_inherited_pytest_options_cannot_turn_a_run_into_a_no_op(tmp_path, monkeypatch):
    """PYTEST_ADDOPTS=--collect-only would exit 0 without running a test."""
    monkeypatch.setenv("PYTEST_ADDOPTS", "--collect-only")
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD.replace("a + b", "a - b"))
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    ok, out = run_tests(draft, tests, "hw1.py")
    assert not ok


def test_a_standard_library_module_is_never_the_module_under_test(tmp_path):
    tests = tmp_path / "t.py"
    tests.write_text("from statistics import mean\nfrom hw1 import add\n")
    assert imported_module(tests) == "hw1.py"


def test_a_module_level_return_fails_the_syntax_check(tmp_path):
    """ast.parse accepts it; the compiler does not, and neither would the
    grader's interpreter."""
    f = tmp_path / "x.py"; f.write_text("return 1\n")
    assert "return" in syntax_check(f)


def test_a_name_the_runner_relies_on_is_refused():
    """A draft copied in as pytest.py is what `python -m pytest` imports."""
    for bad in ("pytest.py", "conftest.py", "test_hw1.py", "Pytest.py"):
        with pytest.raises(UnsafeName):
            safe_name(bad)


def test_the_fallback_upload_name_is_a_bare_safe_filename():
    assert fallback_name("COM-1300-101: Homework 1 / part A", "py") == \
        "COM-1300-101 Homework 1 part A.py"


def test_finishing_a_run_never_moves_the_count_backwards(tmp_path, monkeypatch):
    """Run 1 finishing after run 3 was reserved must not write 1 back."""
    import subprocess, json
    draft = tmp_path / "COM-1300-101-1.py"; draft.write_text(GOOD)
    tests = tmp_path / "COM-1300-101-1.tests.py"; tests.write_text(TESTS)
    counter = tmp_path / "COM-1300-101-1.runs.json"

    class Done:
        returncode, stdout, stderr = 0, "1 passed", ""

    def other_runs_reserve(*a, **kw):
        counter.write_text(json.dumps({"runs": 3}))
        return Done()
    monkeypatch.setattr(subprocess, "run", other_runs_reserve)
    run_tests(draft, tests, "hw1.py")
    assert runs_so_far(draft) == 3
    with pytest.raises(RunCapReached):
        run_tests(draft, tests, "hw1.py")


def test_an_inferred_module_that_is_reserved_is_not_used(tmp_path):
    tests = tmp_path / "t.py"; tests.write_text("from conftest import add\n")
    assert imported_module(tests) == ""


def test_a_reserved_title_still_yields_a_safe_fallback_name():
    assert fallback_name("Setup", "py") == "draft.py"
