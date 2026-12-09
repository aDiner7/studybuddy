"""Migration 0138 seeds ~1700 verified Canvas schools into `universities` (task 2026-10-23).

The seed must: insert VU Amsterdam and the US set with a unique slug derived from the Canvas host; reuse an
origin that already exists rather than duplicate it (the seeded Yeshiva from 0002); and leave `email_domains`
empty on every seeded row, because that column drives sign-in-door matching and seeding must not change which
Canvas any existing student signs in to. Downgrade removes only the seeded rows nothing references. The chooser
turns into a name search so ~1700 schools never render as 1700 radios.
"""
from __future__ import annotations

import importlib.util
import uuid

from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, text

from studybuddy_server import db
from studybuddy_server.db import MIGRATIONS, shared_scope
from tests.server.test_dashboard import _csrf, _sign_in, client  # noqa: F401  (client is a fixture)


def _load_migration():
    """Import the 0138 module by path — its name starts with a digit, so a normal import can't."""
    path = MIGRATIONS / "versions" / "0138_seed_universities.py"
    spec = importlib.util.spec_from_file_location("seed_0138", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _uni(engine, origin):
    with shared_scope(engine) as c:
        return c.execute(text("SELECT id, slug, name, timezone, email_domains, added_by_student FROM universities "
                              "WHERE lower(canvas_origin) = lower(:o)"), {"o": origin}).first()


# ------------------------------------------------------------------ the seed

def test_seed_inserts_vu_amsterdam(app_engine):
    vu = _uni(app_engine, "https://canvas.vu.nl")
    assert vu is not None, "VU Amsterdam is seeded"
    assert vu.slug == "canvas-vu-nl" and vu.name == "Vrije Universiteit Amsterdam"
    assert vu.timezone == "Europe/Amsterdam"
    assert list(vu.email_domains) == [], "a seeded school never carries an email domain"
    assert vu.added_by_student is False, "a seeded school is never flagged added by a student (migration 0139)"


def test_seed_inserts_a_sample_us_school(app_engine):
    harvard = _uni(app_engine, "https://canvas.harvard.edu")
    assert harvard is not None and harvard.slug == "canvas-harvard-edu"
    assert harvard.name == "Harvard University" and harvard.timezone == "America/New_York"
    assert list(harvard.email_domains) == []


def test_an_existing_origin_is_not_duplicated_and_is_left_untouched(app_engine):
    """Idempotent with an existing origin: Yeshiva was seeded by 0002 before 0138; the bulk seed's
    ON CONFLICT (canvas_origin) DO NOTHING leaves exactly that one row, slug and domain intact."""
    with shared_scope(app_engine) as c:
        rows = c.execute(text("SELECT slug, email_domains FROM universities "
                              "WHERE canvas_origin = 'https://yu.instructure.com'")).all()
    assert len(rows) == 1, "the pre-existing Yeshiva row is reused, never a second one"
    assert rows[0].slug == "yu", "0138 did not renumber the existing slug"
    assert list(rows[0].email_domains) == ["yu.edu"], "the existing row's sign-in domain is untouched"


def test_no_seeded_row_gained_an_email_domain(app_engine):
    """The whole point of leaving email_domains empty: the only university with a domain is the one 0025 gave
    one (Yeshiva). A ~1700-row seed that populated this column would silently re-route students at sign-in."""
    with shared_scope(app_engine) as c:
        domained = {r.slug for r in c.execute(
            text("SELECT slug FROM universities WHERE email_domains <> '{}'")).all()}
    assert domained == {"yu"}, f"only Yeshiva should carry a sign-in domain, got {domained}"


def test_many_schools_were_seeded_with_unique_slugs(app_engine):
    with shared_scope(app_engine) as c:
        total = c.execute(text("SELECT count(*) FROM universities")).scalar()
        distinct_slugs = c.execute(text("SELECT count(DISTINCT slug) FROM universities")).scalar()
    assert total > 1500, "the full verified set is seeded"
    assert distinct_slugs == total, "every university has a unique slug"


# ------------------------------------------------------------------ downgrade

def test_downgrade_removes_only_unreferenced_seeded_rows(pg_cluster):
    """Downgrade deletes the seeded schools, but never one a student/course/term references, nor one given a
    sign-in domain. A throwaway database so the session's shared one is left at head for the other tests."""
    sock = pg_cluster["sock"]
    name = "studybuddy_seed_" + uuid.uuid4().hex[:8]
    admin = f"postgresql+psycopg://postgres@/postgres?host={sock}"
    with create_engine(admin, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='studybuddy_owner') "
                       "THEN CREATE ROLE studybuddy_owner LOGIN CREATEROLE; END IF; END $$"))
        c.execute(text(f'CREATE DATABASE "{name}" OWNER studybuddy_owner'))
    owner_url = f"postgresql+psycopg://studybuddy_owner@/{name}?host={sock}"
    db.migrate(owner_url, app_password="app-pw", billing_password="billing-pw")
    engine = create_engine(owner_url)

    harvard = _uni(engine, "https://canvas.harvard.edu")
    assert harvard is not None and _uni(engine, "https://canvas.vu.nl") is not None
    # A course hangs off Harvard: downgrade must keep it. (Yeshiva is kept by its sign-in domain.)
    with engine.begin() as c:
        c.execute(text("INSERT INTO courses (university_id, canvas_course_id, name) VALUES (:u, 1, 'Intro')"),
                  {"u": harvard.id})
        # A pre-existing, unreferenced, domainless row whose origin is NOT in the seed: the migration never
        # inserted it, so downgrade must leave it even though it looks exactly like a removable seeded row.
        c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) "
                       "VALUES ('kept', 'Kept College', 'https://canvas.kept-demo.example', 'UTC')"))

    # Run 0138's downgrade in isolation (the schema is a merge point, so a relative alembic walk is ambiguous):
    # bind the operations proxy to one connection and call the migration's own downgrade().
    mod = _load_migration()
    with engine.begin() as conn:
        ctx = MigrationContext.configure(conn)
        with Operations.context(ctx):
            mod.downgrade()

    assert _uni(engine, "https://canvas.vu.nl") is None, "an unreferenced seeded school is removed"
    assert _uni(engine, "https://canvas.harvard.edu") is not None, "a referenced seeded school is kept"
    assert _uni(engine, "https://yu.instructure.com") is not None, "a domained school is kept"
    assert _uni(engine, "https://canvas.kept-demo.example") is not None, \
        "a row the migration never inserted is kept, even if it looks removable"
    engine.dispose()


# ------------------------------------------------------------------ the chooser is now a search

def test_the_chooser_searches_by_name(client):  # noqa: F811
    _sign_in(client)
    hit = client.get("/canvas/ext/school", params={"school": "Harvard"})
    assert hit.status_code == 200 and "Harvard University" in hit.text
    assert "type=radio" in hit.text, "a match is offered as a pick"


def test_the_chooser_does_not_list_everything_without_a_search(client):  # noqa: F811
    _sign_in(client)
    blank = client.get("/canvas/ext/school")
    assert blank.status_code == 200 and "Choose your school" in blank.text
    assert "type=radio" not in blank.text, "no school is listed until the student searches"
    assert "My school isn't listed" in blank.text


def test_a_search_with_no_match_offers_the_custom_form(client):  # noqa: F811
    _sign_in(client)
    r = client.get("/canvas/ext/school", params={"school": "Nonexistent Qzxzqq College"})
    assert r.status_code == 200 and "No school matches" in r.text
    assert "/canvas/ext/school/add" in r.text


def test_a_broad_search_is_capped_not_a_wall(client):  # noqa: F811
    _sign_in(client)
    r = client.get("/canvas/ext/school", params={"school": "University"})
    from studybuddy_server.app import SCHOOL_LIST_LIMIT
    assert r.text.count("type=radio") <= SCHOOL_LIST_LIMIT, "the match list is capped"
    assert "narrow" in r.text, "and says to narrow the search"


def test_search_wildcards_are_literal(client):  # noqa: F811
    _sign_in(client)
    # A typed '%' must match the character, not every row: this name exists nowhere, so no pick is offered.
    r = client.get("/canvas/ext/school", params={"school": "%"})
    assert r.status_code == 200 and "type=radio" not in r.text
