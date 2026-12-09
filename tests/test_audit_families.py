"""The audit must look at CLASS SESSIONS and nothing else.

It compares the calendar against the class blocks the extracts produce, so
every other family this tool writes -- deadlines, study blocks, and now the
soccer schedule -- is not its business. It used to exclude them by NAMING
them, which is a denylist: correct until the next family appears.

One did. Fifty-two soccer events were reported EXTRA and the audit exited 1
on two consecutive sweeps, after six clean ones. The file's own comment
already records the lesson from the last time this happened -- "an audit that
cries wolf gets ignored exactly when it matters" -- so the fix is to stop
listing what to ignore and state what to audit.
"""
import importlib.util
import pathlib
import sys


def _audit():
    root = pathlib.Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "audit_mod", root / "scripts" / "audit_calendar.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["audit_mod"] = mod
    spec.loader.exec_module(mod)
    return mod


def test_a_class_block_is_audited():
    a = _audit()
    assert a.is_class_block("canvas-agent-eco-1010-block0-2026-09-09@localhost")
    assert a.is_class_block("canvas-agent-jth-1101-block1@localhost")


def test_the_other_families_are_not():
    a = _audit()
    for uid in ("canvas-agent-due-537342@localhost",
                "canvas-agent-study-eco-1010-20261007t2000",
                "canvas-agent-soccer-2026-09-09@localhost"):
        assert not a.is_class_block(uid), uid


def test_a_family_nobody_has_invented_yet_is_not_audited():
    """The point of the change: an allowlist does not need updating when the
    next writer appears, and a new family cannot make the audit cry wolf."""
    a = _audit()
    assert not a.is_class_block("canvas-agent-gym-2026-09-09@localhost")


def test_a_past_session_of_a_dropped_course_is_kept_history_not_extra():
    """The prune keeps a dropped course's earlier classes -- they happened.
    Reporting them EXTRA every day for a term is the wolf-crying this file
    exists to stop."""
    from datetime import date
    a = _audit()
    today = date(2026, 9, 5)
    past = "canvas-agent-jud-2640-block0-2026-09-03@localhost"
    future = "canvas-agent-jud-2640-block0-2026-09-08@localhost"
    assert a.is_kept_history(past, {"JUD-2640"}, today)
    assert not a.is_kept_history(future, {"JUD-2640"}, today), "still an orphan"
    assert not a.is_kept_history(past, set(), today), "a live course's past is audited"
    assert not a.is_kept_history("canvas-agent-jud-2640-block0@localhost", {"JUD-2640"}, today)
