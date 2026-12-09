"""Redraw every notes diagram cached in an older style (2026-09-28).

The reader only shows pictures already in diagram_cache, and nothing
re-renders an old chapter, so a change of style reaches existing notes only
through this pass. Run once on the worker after a deploy that changes
studybuddy.mermaid.STYLE:

    python -m studybuddy_server.redraw

Idempotent: a picture already in the current style is not drawn again.
"""
from __future__ import annotations

import logging
import sys
import uuid

from sqlalchemy import Engine

from studybuddy_server import documents, weekly
from studybuddy_server.nightly import linked_students

log = logging.getLogger(__name__)


def student(engine: Engine, sid: uuid.UUID) -> tuple[int, int]:
    """The student's notes diagrams drawn in this pass, and those whose
    render failed (each keeps its old picture)."""
    drawn = failed = 0

    def render(source: str) -> bytes | None:
        nonlocal drawn, failed
        png = documents.mermaid.png_of(source)
        ok = documents.mermaid.current(documents.mermaid.stamped(png or b""))    # the cache's own rule
        drawn, failed = drawn + ok, failed + (not ok)
        return png
    cache = documents.DiagramCache(engine, sid, render)
    for row in weekly._notes(engine, sid):
        sources = [m for m in ((row["meta"] or {}).get("mermaid") or []) if isinstance(m, str) and m.strip()]
        for source in sources + documents.mermaid_sources(row["content"]):
            cache.png(source)
    return drawn, failed


def _engine() -> Engine:
    from studybuddy_server.db import app_engine
    from studybuddy_server.settings import ServerSettings
    return app_engine(ServerSettings.from_env().database_url)


def main() -> int:
    """Nonzero when any diagram is still in an older style: a missing
    renderer returns None, not an error, and must not read as done."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    engine = _engine()
    incomplete = 0
    for sid in linked_students(engine):
        try:
            drawn, failed = student(engine, sid)
            log.info("%s: %d redrawn, %d failed", sid, drawn, failed)
            incomplete += failed
        except Exception:                             # noqa: BLE001 - one student, one line
            log.exception("%s: redraw failed", sid)
            incomplete += 1
    return 1 if incomplete else 0


if __name__ == "__main__":
    sys.exit(main())
