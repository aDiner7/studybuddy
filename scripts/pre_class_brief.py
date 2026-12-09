"""Notify shortly before a class: where you left off, and what's new.

    PYTHONPATH=src python scripts/pre_class_brief.py            # notify + record
    PYTHONPATH=src python scripts/pre_class_brief.py --dry-run  # report only

Exit codes: 0 = nothing to send, 10 = brief sent, 1 = error.

Run it OFTEN (every 5 minutes). It is cheap, reads only local files, and fires
at most once per class session -- the dedup is on the session's uid, so polling
frequently costs nothing and only makes the 15-minute lead more accurate.

Deliberately silent when there is nothing to say. Google Calendar already
announces the time and room; a second notification repeating that is noise, and
a channel that cries wolf gets muted along with the briefs worth reading.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_dashboard import EXTRACT_DIR, class_events, load_extract  # noqa: E402
from studybuddy.platform import notify
from studybuddy.brief import compose, upcoming_session             # noqa: E402
from studybuddy.notes import parse_note                            # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
NOTES_DIR = ROOT / "data" / "notes"
MATERIAL_DIR = ROOT / "data" / "cache" / "material"
SENT_FILE = ROOT / "data" / "cache" / "brief-sent.json"


def load_sent() -> set[str]:
    try:
        return set(json.loads(SENT_FILE.read_text())["sent"])
    except (OSError, ValueError, KeyError, TypeError):
        return set()


def save_sent(sent: set[str], keep: int = 500) -> None:
    SENT_FILE.parent.mkdir(parents=True, exist_ok=True)
    SENT_FILE.write_text(json.dumps({"sent": sorted(sent)[-keep:]}, indent=2))




def sessions_and_notes():
    sessions, notes = [], []
    for path in sorted(EXTRACT_DIR.glob("*.json")):
        extract = load_extract(path.stem)
        if extract:
            sessions.extend(class_events(extract, path.stem))
    for path in sorted(NOTES_DIR.glob("**/*.md")) if NOTES_DIR.exists() else []:
        try:
            notes.append(parse_note(path.read_text()))
        except ValueError:
            continue            # a malformed note must not block a brief
    return sessions, notes


def material_for(course: str) -> list[str]:
    folder = MATERIAL_DIR / course
    return [p.stem for p in sorted(folder.glob("*.txt"))] if folder.exists() else []


def main() -> int:
    now = datetime.now()
    try:
        sessions, notes = sessions_and_notes()
    except Exception as exc:                  # noqa: BLE001 - report, don't crash
        print(f"pre-class brief FAILED: {type(exc).__name__}: {exc}")
        return 1

    session = upcoming_session(sessions, now)
    if session is None:
        print("no class starting soon")
        return 0

    # uid alone would re-fire every term for a recurring block, so key on the
    # specific occurrence.
    key = f"{session.uid}@{session.start:%Y-%m-%dT%H:%M}"
    sent = load_sent()
    if key in sent:
        print(f"already briefed {key}")
        return 0

    brief = compose(session, notes, material_for(session.summary.split(" — ")[0]))
    if brief is None:
        print(f"{session.summary.split(' — ')[0]} starts soon, but there is "
              "nothing to add beyond the calendar -- staying quiet")
        return 0

    print(brief.headline(now))
    print(brief.body())

    if "--dry-run" not in sys.argv:
        notify(brief.headline(now), brief.body())
        save_sent(sent | {key})
    return 10


if __name__ == "__main__":
    raise SystemExit(main())
