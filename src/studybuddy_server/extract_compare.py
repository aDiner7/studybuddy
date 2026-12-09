"""Would a cheaper model's extract, checked, have been as good as the one
stored (decision 2026-10-01, Haiku extracts the syllabus, Jev checks it, and
Sonnet is asked only when flagged). Run where the extracts are:

    python -m studybuddy_server.extract_compare <email> [haiku|sonnet] [effort]

Every syllabus StudyBuddy holds an extract of is extracted again, by Haiku 4.5
or by Sonnet 5.5 (at the effort given, or the model's own default),
put through the checks (`extraction.cascade_flags`), and set beside the
stored extract: whether the grade weights match, how many key dates do,
and whether a check would have sent the
syllabus on to the larger model. A syllabus whose weights differ and that
no check flagged is MISSED: that is what the night must never do. The owner
reads the lines by hand, since the stored extract can be the one that is
wrong. Nothing is stored. Admins only. It spends a few cents on StudyBuddy's
Anthropic key.
"""
from __future__ import annotations

import sys
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from studybuddy.extract.syllabus import SyllabusExtract
from studybuddy_server import extraction, jev
from studybuddy_server.db import shared_scope
from studybuddy_server.scorer_compare import PER_MILLION_IN

HAIKU, SONNET = "claude-haiku-4-5", "claude-sonnet-5-5"
MODELS = {"haiku": HAIKU, "sonnet": SONNET}
SONNET_TOKENS = 16000       # Sonnet 5.5 thinks before it answers, and its thinking counts against the ceiling
# Anthropic's list prices in dollars per million tokens, in and out (its model table dated 2026-09-25).
PRICES = {HAIKU: (1.00, 5.00), SONNET: (2.00, 10.00), "claude-opus-5": (5.00, 25.00)}


def _weights(x: SyllabusExtract) -> list:
    return sorted(round(c.weight_pct, 1) for c in x.components)


def compare(engine: Engine, sid: uuid.UUID, api: Any, client: jev.Jev | None, admins: tuple[str, ...],
            model: str = HAIKU, effort: str | None = None) -> dict:
    """Print each syllabus with what the model got and whether a check caught
    it, then the totals and what the run cost. Returns the counts."""
    name = next(k for k, v in MODELS.items() if v == model).capitalize()
    with engine.connect() as c:
        email = c.execute(text("SELECT email FROM students WHERE id = :s"), {"s": sid}).scalar()
    if (email or "").lower() not in admins:
        raise SystemExit("not an admin's account: the comparison is an admin's own")
    with shared_scope(engine) as c:
        rows = c.execute(text(
            "SELECT co.code, m.filename, m.text, x.payload FROM courses co "
            f"JOIN course_extracts x ON x.id = {extraction.POOLED_ID} "
            "JOIN course_materials m ON m.id = x.material_id WHERE m.text IS NOT NULL ORDER BY co.code, co.id")).all()
    spent: dict = {}
    wrong = missed = escalated = 0
    stopped = None
    for r in rows:
        stored = SyllabusExtract.model_validate(r.payload)
        try:
            got = extraction.call_model(r.text[:extraction.MAX_SYLLABUS_CHARS], api, model, spent,
                                        max_tokens=SONNET_TOKENS if model == SONNET else 8000, effort=effort)
        except Exception as exc:                                # noqa: BLE001 - a syllabus the model cannot extract is one it failed
            escalated += 1
            print(f"  no extract  {r.code}  {r.filename}  ({type(exc).__name__}): escalates")
            continue
        try:
            flags = extraction.cascade_flags(got, r.text, client if stopped is None else None)
        except Exception as exc:                                # noqa: BLE001 - TypeSafe down: code's checks for the rest
            stopped = f"TypeSafe stopped ({type(exc).__name__}); code's checks alone from {r.code}"
            flags = extraction.code_flags(got, r.text)
        same = _weights(got) == _weights(stored)
        wrong += not same
        escalated += bool(flags)
        missed += not same and not flags
        theirs, ours = {k.date for k in stored.key_dates}, {k.date for k in got.key_dates}
        verdict = "MISSED" if not same and not flags else ("flagged" if flags else "kept")
        print(f"  {verdict:7}  {r.code}  {r.filename}  weights {'same' if same else 'differ'}  "
              f"dates {len(theirs & ours)}/{len(theirs)} (found {len(ours)})"
              f"{'' if got.grading_scheme == stored.grading_scheme else f'  scheme {got.grading_scheme} (stored {stored.grading_scheme})'}")
        if not same:
            print(f"             stored {_weights(stored)}  {name} {_weights(got)}")
        for f in flags:
            print(f"             - {f}")
    if stopped:
        print(f"stopped: {stopped}")
    n, tin, tout = len(rows), spent.get("input_tokens", 0), spent.get("output_tokens", 0)
    cost = {m: (tin * i + tout * o) / 1e6 for m, (i, o) in PRICES.items()}
    print(f"{n} syllabus(es): {name}'s weights differ from the stored on {wrong}; {escalated} flagged by a check; "
          f"{missed} MISSED")
    print(f"{name}{f' at {effort} effort' if effort else ''}: {tin} tokens in, {tout} out, ${cost[model]:.4f} at list price")
    if client is not None:
        print(f"Jev: {client.requests} request(s), {client.input_tokens} tokens in, "
              f"${client.input_tokens * PER_MILLION_IN / 1e6:.5f} at list price")
    if n and model == HAIKU:
        cascade = cost[HAIKU] + cost[SONNET] * escalated / n
        print(f"The same tokens: Opus 5 ${cost['claude-opus-5']:.4f}, Sonnet 5.5 ${cost[SONNET]:.4f}, "
              f"Haiku then Sonnet 5.5 on the flagged ${cascade:.4f} (a larger model that thinks writes more than this counts)")
    elif n:
        print(f"The same tokens on Opus 5: ${cost['claude-opus-5']:.4f} (Opus thinks too, and its own count is not known here)")
    return {"syllabi": n, "wrong": wrong, "missed": missed, "escalated": escalated}


def main() -> int:
    import anthropic

    from studybuddy_server.db import migrate_engine
    from studybuddy_server.settings import ServerSettings
    if len(sys.argv) not in (2, 3, 4) or (len(sys.argv) > 2 and sys.argv[2] not in MODELS):
        raise SystemExit("usage: python -m studybuddy_server.extract_compare <email> [haiku|sonnet] [effort]")
    engine = migrate_engine()
    with engine.connect() as c:
        ids = c.execute(text("SELECT id FROM students WHERE lower(email) = :e"), {"e": sys.argv[1].lower()}).scalars().all()
    if len(ids) != 1:
        raise SystemExit(f"{len(ids)} accounts have that email; one is needed")
    compare(engine, ids[0], anthropic.Anthropic(), jev.from_env(), ServerSettings.from_env().admin_emails,
            MODELS[sys.argv[2]] if len(sys.argv) > 2 else HAIKU, sys.argv[3] if len(sys.argv) > 3 else None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
