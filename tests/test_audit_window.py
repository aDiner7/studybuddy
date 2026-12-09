"""The audit sweeps the span the extracts describe, not a hardcoded Fall 2026.

The window was a literal pair of timestamps. A second student, or next term,
would have been audited against the wrong months and reported clean.
"""
import importlib.util
import pathlib
import sys
from datetime import date
from types import SimpleNamespace


def _audit():
    root = pathlib.Path(__file__).resolve().parent.parent
    spec = importlib.util.spec_from_file_location(
        "audit_mod_window", root / "scripts" / "audit_calendar.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["audit_mod_window"] = mod
    spec.loader.exec_module(mod)
    return mod


def _extract(start, end):
    return SimpleNamespace(term_start=start, term_end=end)


def test_window_brackets_the_earliest_start_and_latest_end():
    lo, hi = _audit().audit_window(
        [_extract("2027-01-19", "2027-05-20"), _extract("2027-01-25", "2027-05-12")])
    assert lo.startswith("2027-01-12T00:00:00")     # a week before the earliest start
    assert hi.startswith("2027-06-03T00:00:00")     # two weeks after the latest end
    assert lo.endswith("-05:00") and hi.endswith("-04:00")   # New York, DST-aware


def test_window_survives_a_provisional_extract_with_no_end():
    lo, hi = _audit().audit_window(
        [_extract("2026-08-31", None)], today=date(2026, 9, 3))
    assert lo.startswith("2026-08-24")
    assert hi.startswith("2027-01-07")             # today + 16 weeks + 14 days


def test_window_with_no_extracts_brackets_today():
    lo, hi = _audit().audit_window([], today=date(2026, 9, 3))
    assert lo.startswith("2026-08-27") and hi.startswith("2027-01-07")
