"""The migration graph is one unbroken line (G6 data safety).

Fast and DB-free: it reads the files under migrations/versions and checks
the three ways the chain has actually broken —

- two files sharing a numeric filename prefix (0135 clashed three ways on
  2026-10-22),
- two files declaring the same `revision` id (alembic silently keeps one,
  so the other's schema change never runs),
- a `down_revision` that names nothing, or a fork that leaves more than one
  head (alembic's `upgrade head` then refuses to run at all).

A gap in the numbers (a missing 0118) is fine: alembic chains on
`revision`/`down_revision`, not on the filename, so only the chain is checked.
"""
from __future__ import annotations

import re
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[2] / "src" / "studybuddy_server" / "migrations" / "versions"

_REV = re.compile(r"^revision\s*=\s*['\"]([^'\"]+)['\"]", re.M)
_DOWN = re.compile(r"^down_revision\s*=\s*(?:['\"]([^'\"]+)['\"]|None)", re.M)
_PREFIX = re.compile(r"^(\d+)_")


def _migrations() -> list[dict]:
    out = []
    for path in sorted(VERSIONS.glob("*.py")):
        if path.name == "__init__.py":
            continue
        text = path.read_text()
        rev = _REV.search(text)
        down = _DOWN.search(text)
        assert rev, f"{path.name}: no revision = '...' line"
        assert down, f"{path.name}: no down_revision = line"
        prefix = _PREFIX.match(path.name)
        assert prefix, f"{path.name}: filename does not start with a number_"
        out.append({"file": path.name, "prefix": prefix.group(1),
                    "revision": rev.group(1), "down": down.group(1)})  # down is None -> group(1) is None
    return out


def test_filename_prefixes_are_unique() -> None:
    by_prefix: dict[str, list[str]] = {}
    for m in _migrations():
        by_prefix.setdefault(m["prefix"], []).append(m["file"])
    dupes = {p: fs for p, fs in by_prefix.items() if len(fs) > 1}
    assert dupes == {}, f"duplicate migration number prefixes: {dupes}"


def test_revision_ids_are_unique() -> None:
    by_rev: dict[str, list[str]] = {}
    for m in _migrations():
        by_rev.setdefault(m["revision"], []).append(m["file"])
    dupes = {r: fs for r, fs in by_rev.items() if len(fs) > 1}
    assert dupes == {}, f"duplicate revision ids: {dupes}"


def test_the_chain_is_linear_with_one_base_and_one_head() -> None:
    migs = _migrations()
    revisions = {m["revision"] for m in migs}
    downs = [m["down"] for m in migs]

    bases = [m["file"] for m in migs if m["down"] is None]
    assert len(bases) == 1, f"there must be exactly one base (down_revision = None); found {bases}"

    for m in migs:
        if m["down"] is not None:
            assert m["down"] in revisions, (
                f"{m['file']}: down_revision {m['down']!r} names no known revision")

    # A head is a revision no other migration points back to.
    pointed_to = {d for d in downs if d is not None}
    heads = sorted(revisions - pointed_to)
    assert len(heads) == 1, f"the graph must have exactly one head; found {heads}"

    # And the single line from base to head reaches every revision: no cycle,
    # no detached cluster.
    nxt: dict[str | None, str] = {}
    for m in migs:
        nxt.setdefault(m["down"], m["revision"])
    chain, cur = [], None
    seen: set[str] = set()
    while cur in nxt:
        cur = nxt[cur]
        assert cur not in seen, f"cycle through revision {cur}"
        seen.add(cur)
        chain.append(cur)
    assert set(chain) == revisions, (
        f"revisions not on the base-to-head line: {sorted(revisions - set(chain))}")
