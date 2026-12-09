"""Rebuild src/studybuddy_server/board_seed.json: the companies whose internships
appear in SimplifyJobs' public internship list with an apply link on a board
StudyBuddy reads (plan 2026-10-11, F1): Greenhouse, Lever, Ashby, and since
2026-10-19 SmartRecruiters, Workable and Workday. Only facts are kept, the
vendor, the board's slug and the company's name; no listing is copied, since
the list carries no licence. Run by hand and commit the result:

    .venv/bin/python scripts/board_seed.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from studybuddy_server import boards  # noqa: E402

SOURCE = "https://raw.githubusercontent.com/SimplifyJobs/Summer2026-Internships/dev/.github/scripts/listings.json"
OUT = Path(__file__).resolve().parents[1] / "src" / "studybuddy_server" / "board_seed.json"


def seed(listings: list) -> list[list[str]]:
    """[vendor, slug, company] once each, sorted: a board StudyBuddy would not read is left out. The board is taken
    from the apply link as `boards.from_url` takes one from a found posting, so the seed and the night agree."""
    got: dict[tuple[str, str], str] = {}
    for x in listings:
        url, name = x.get("url") or "", (x.get("company_name") or "").strip()[:200]
        board = boards.from_url(url) if isinstance(url, str) else None
        if board and name:
            got.setdefault(board, name)
    return [[v, s, n] for (v, s), n in sorted(got.items())]


def main() -> int:
    rows = seed(httpx.get(SOURCE, timeout=60, follow_redirects=False).raise_for_status().json())
    OUT.write_text("[\n" + ",\n".join(json.dumps(r) for r in rows) + "\n]\n")
    print(f"{len(rows)} boards written to {OUT.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
