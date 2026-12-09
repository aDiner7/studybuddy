"""Seed the universities table with verified Canvas schools (task 2026-10-23).

1705 active US institutions plus VU Amsterdam, each proved a genuine Canvas
instance the same way the self-serve "my school isn't listed" flow proves one
(decision 2026-10-23): an unauthenticated GET /api/v1/users/self that returns a
401 carrying Canvas's own realm or X-Canvas-Meta. Provenance and the columns are
in ``data/PROVENANCE.md`` beside the CSV this reads.

Chains after ``0137_onboarding_events``. (``0135a_bamboohr`` was a duplicate of
``0136_bamboohr`` and was removed in #329, so this no longer merges two heads.)

Each seeded row, reusing the self-serve helpers so a seeded school is
byte-for-byte what the self-serve path would create:
  - ``canvas_origin``: ``normalize_origin(csv canvas_url)``.
  - ``slug``: ``slug_for(host)``, suffixed on collision against both the existing
    rows and this batch, exactly as the self-serve ``_unique_slug`` does.
  - ``name``: ``clean_name(csv name, host)``; ``timezone``: the CSV IANA zone, or UTC.
  - ``email_domains``: LEFT EMPTY. It drives sign-in-door matching (0025_email_domains
    and the COALESCE lookups in app.py): a school with no email_domains is invisible
    to it, so seeding ~1700 schools changes which Canvas no existing student signs in
    to or matches. A seeded school earns a domain only by a separate, deliberate decision.

``ON CONFLICT (canvas_origin) DO NOTHING``: a school already present (the seeded
Yeshiva, or one a student added self-serve) is left exactly as it is — and, so
downgrade removes *only* what this migration actually inserted and never a
pre-existing row it skipped, the ids this INSERT returns are recorded in a
``_seed_0138_rows`` bookkeeping table. Downgrade deletes those, still skipping
any a student/course/term references or that was later given a sign-in domain,
then drops the bookkeeping table.

Revision ID: 0138
Revises: 0137
"""
from __future__ import annotations

import csv
from pathlib import Path
from urllib.parse import urlsplit

from alembic import op
from sqlalchemy import text

from studybuddy_server import canvas_probe

revision = "0138"
down_revision = "0137"

_CSV = Path(__file__).resolve().parent.parent / "data" / "canvas_schools.csv"


def _unique(base: str, taken: set[str]) -> str:
    """``base``, or ``base-2``, ``base-3``… — the first not already in ``taken`` (the self-serve rule)."""
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


def _seed_rows() -> list[dict]:
    """(slug, name, origin, tz) per CSV row that normalizes, slugs unique against existing rows and this batch,
    origins deduped. A row whose origin already exists is skipped (ON CONFLICT would drop it anyway)."""
    bind = op.get_bind()
    taken = {r.slug for r in bind.execute(text("SELECT slug FROM universities")).all()}
    seen = {r.canvas_origin.lower() for r in bind.execute(text("SELECT canvas_origin FROM universities")).all()}
    rows: list[dict] = []
    with _CSV.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                origin = canvas_probe.normalize_origin(row["canvas_url"])
            except canvas_probe.InvalidOrigin:
                continue
            if origin.lower() in seen:
                continue
            seen.add(origin.lower())
            host = urlsplit(origin).hostname or ""
            slug = _unique(canvas_probe.slug_for(host), taken)
            taken.add(slug)
            rows.append({"slug": slug, "name": canvas_probe.clean_name(row.get("name"), host),
                         "origin": origin, "tz": (row.get("timezone") or "").strip() or "UTC"})
    return rows


def upgrade() -> None:
    # The bookkeeping table records exactly which universities this INSERT creates, so downgrade can delete
    # those and only those — never a pre-existing row ON CONFLICT skipped.
    op.execute("CREATE TABLE _seed_0138_rows (university_id uuid PRIMARY KEY)")
    rows = _seed_rows()
    if not rows:
        return
    values = ", ".join(f"(:slug{i}, :name{i}, :origin{i}, :tz{i})" for i in range(len(rows)))
    params: dict[str, str] = {}
    for i, r in enumerate(rows):
        params[f"slug{i}"], params[f"name{i}"] = r["slug"], r["name"]
        params[f"origin{i}"], params[f"tz{i}"] = r["origin"], r["tz"]
    # A data-modifying CTE: the INSERT returns the ids it actually created (ON CONFLICT rows return nothing),
    # and those ids land in the bookkeeping table in the same statement.
    op.get_bind().execute(text(
        "WITH ins AS (INSERT INTO universities (slug, name, canvas_origin, timezone) "
        f"VALUES {values} ON CONFLICT (canvas_origin) DO NOTHING RETURNING id) "
        "INSERT INTO _seed_0138_rows (university_id) SELECT id FROM ins"), params)


def downgrade() -> None:
    # Only rows this migration inserted (the bookkeeping table), and only one nothing references and no one gave
    # a domain (email_domains stays '{}' for a seeded row): never a school a student is bound to, a course/term
    # hangs off, or sign-in matches.
    op.execute(
        "DELETE FROM universities AS u USING _seed_0138_rows t WHERE u.id = t.university_id "
        "AND u.email_domains = '{}' "
        "AND NOT EXISTS (SELECT 1 FROM students s WHERE s.university_id = u.id) "
        "AND NOT EXISTS (SELECT 1 FROM courses c WHERE c.university_id = u.id) "
        "AND NOT EXISTS (SELECT 1 FROM terms te WHERE te.university_id = u.id)")
    op.execute("DROP TABLE _seed_0138_rows")
