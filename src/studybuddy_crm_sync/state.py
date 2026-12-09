"""The sync cursor: the last signup successfully upserted.

A signup is identified by the keyset tuple ``(created_at, id)`` -- the same
order `crm_signups` returns -- so paging is exact even when many students
share a `created_at`. The cursor is written atomically (temp file + rename)
and only after a record's upsert succeeds, so an interrupted or failed run
never advances past a record it did not finish.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Cursor:
    created_at: datetime
    student_id: str

    def as_tuple(self) -> tuple[datetime, str]:
        return (self.created_at, self.student_id)


def load(path: Path) -> Cursor | None:
    """The stored cursor, or None for a first run / absent file."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, json.JSONDecodeError) as e:
        raise StateError(f"cannot read cursor file {path}: {e}") from None
    try:
        created = datetime.fromisoformat(raw["last_created_at"])
        return Cursor(created_at=created, student_id=str(raw["last_id"]))
    except (KeyError, TypeError, ValueError) as e:
        raise StateError(f"cursor file {path} is malformed: {e}") from None


def save(path: Path, cursor: Cursor) -> None:
    """Write the cursor atomically. The temp file shares the target's
    directory so os.replace is a rename within one filesystem."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    payload = {
        "last_created_at": cursor.created_at.isoformat(),
        "last_id": cursor.student_id,
    }
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


class StateError(Exception):
    pass
