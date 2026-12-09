"""Text from outside (a PDF's extracted text, a transcript, a Canvas
payload, a model's extract) can carry NUL bytes; a Postgres text column
and a jsonb value both refuse them, and one such row failed a whole night
live on 2026-09-11. They carry no meaning, so they go, at the boundary."""
from __future__ import annotations

from typing import Any


def clean_text(s: str) -> str:
    return s.replace("\x00", "")


def clean_json(obj: Any) -> Any:
    """`obj` with every NUL removed from every string, keys included. When a
    key with a NUL cleans to a key the object already has, the clean key's
    value is kept and the NUL-bearing twin is dropped: explicit, and never
    the reverse (Codex pass G)."""
    if isinstance(obj, str):
        return clean_text(obj)
    if isinstance(obj, dict):
        out: dict = {}
        for k, v in obj.items():
            key = clean_text(k) if isinstance(k, str) else k
            if key in out and key != k:
                continue                    # the clean key already spoke
            if key != k and key in obj:
                continue                    # the clean key comes later; let it
            out[key] = clean_json(v)
        return out
    if isinstance(obj, list):
        return [clean_json(v) for v in obj]
    return obj
