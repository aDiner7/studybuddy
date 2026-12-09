"""The CRM read-only door and role (migration 0135).

`studybuddy_crm_reader` may EXECUTE `crm_signups` and nothing else: no table
grants, so a direct read of students (or any other table) is refused, and the
function -- SECURITY DEFINER -- returns only the six CRM columns across all
students, ordered for keyset paging.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import Engine, create_engine, text

UTC = timezone.utc


@pytest.fixture(scope="module")
def crm_engine(migrated_db: dict, owner_engine: Engine) -> Engine:
    """A login that is a member of studybuddy_crm_reader, as studybuddy_app_login is of
    studybuddy_app. studybuddy_owner has ADMIN on the role it created, so it may grant
    the membership (it may not SET ROLE into it, which is why this exists)."""
    with owner_engine.begin() as c:
        c.execute(text(
            "DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='studybuddy_crm_login') "
            "THEN CREATE ROLE studybuddy_crm_login LOGIN IN ROLE studybuddy_crm_reader; END IF; END $$"))
    url = migrated_db["app"].replace("studybuddy_app_login", "studybuddy_crm_login")
    return create_engine(url)


def _seed(owner_engine: Engine) -> dict:
    """A university, two students at it with instagram handles, created a day
    apart, plus one student with neither school nor handle. Returns ids."""
    with owner_engine.begin() as c:
        uni = c.execute(text(
            "INSERT INTO universities (slug, name, canvas_origin, timezone) "
            "VALUES (:s, :n, :o, 'America/New_York') RETURNING id"),
            {"s": "crm-u-" + uuid.uuid4().hex[:6], "n": "Example University",
             "o": "https://ex-" + uuid.uuid4().hex[:6] + ".instructure.com"}).scalar_one()
        base = datetime(2026, 10, 1, 12, 0, tzinfo=UTC)
        ids = {}
        for key, offset, with_uni, handle in [("a", 0, True, "ada.lovelace"),
                                               ("b", 1, True, "babbage"),
                                               ("c", 2, False, None)]:
            sid = c.execute(text(
                "INSERT INTO students (google_sub, email, name, university_id, created_at) "
                "VALUES (:sub, :email, :name, :uni, :created) RETURNING id"),
                {"sub": uuid.uuid4().hex, "email": f"{key}@example.edu", "name": f"Student {key.upper()}",
                 "uni": uni if with_uni else None, "created": base + timedelta(days=offset)}).scalar_one()
            if handle:
                # A sign-up trigger already made the preferences row; set the handle on it.
                c.execute(text(
                    "INSERT INTO preferences (student_id, instagram) VALUES (:s, :h) "
                    "ON CONFLICT (student_id) DO UPDATE SET instagram = EXCLUDED.instagram"),
                    {"s": sid, "h": handle})
            ids[key] = sid
    return ids


def test_reader_can_execute_the_door_only(owner_engine: Engine):
    with owner_engine.connect() as c:
        can_exec = c.execute(text(
            "SELECT has_function_privilege('studybuddy_crm_reader', "
            "'crm_signups(timestamptz, integer)', 'EXECUTE')")).scalar_one()
        assert can_exec is True
        for tbl in ("students", "preferences", "universities"):
            assert c.execute(text("SELECT has_table_privilege('studybuddy_crm_reader', :t, 'SELECT')"),
                             {"t": tbl}).scalar_one() is False, tbl
        public_exec = c.execute(text(
            "SELECT has_function_privilege('public', "
            "'crm_signups(timestamptz, integer)', 'EXECUTE')")).scalar_one()
        assert public_exec is False, "PUBLIC must not keep EXECUTE"


def test_reader_cannot_read_tables_directly(owner_engine: Engine, crm_engine: Engine):
    _seed(owner_engine)
    with crm_engine.connect() as c:
        with pytest.raises(Exception) as ei:
            c.execute(text("SELECT email FROM students")).all()
        assert "permission denied" in str(ei.value).lower()


def test_door_returns_crm_columns_joined_and_ordered(owner_engine: Engine, crm_engine: Engine):
    ids = _seed(owner_engine)
    with crm_engine.connect() as c:
        rows = c.execute(text(
            "SELECT student_id, email, name, school, instagram, created_at "
            "FROM crm_signups(NULL, 1000)")).all()
    by_id = {str(r.student_id): r for r in rows}
    a = by_id[str(ids["a"])]
    assert a.email == "a@example.edu" and a.name == "Student A"
    assert a.school == "Example University" and a.instagram == "ada.lovelace"
    c_row = by_id[str(ids["c"])]
    assert c_row.school is None and c_row.instagram is None, "left joins yield NULL, not a dropped row"
    # Ordered by (created_at, id): our three appear in creation order.
    seq = [str(r.student_id) for r in rows if str(r.student_id) in {str(v) for v in ids.values()}]
    assert seq == [str(ids["a"]), str(ids["b"]), str(ids["c"])]


def test_since_is_inclusive_and_limit_caps(owner_engine: Engine, crm_engine: Engine):
    ids = _seed(owner_engine)
    cutoff = datetime(2026, 10, 2, 12, 0, tzinfo=UTC)          # student B's created_at
    with crm_engine.connect() as c:
        rows = c.execute(text("SELECT student_id FROM crm_signups(:since, 1000)"),
                         {"since": cutoff}).scalars().all()
        limited = c.execute(text("SELECT student_id FROM crm_signups(NULL, 1)")).all()
    got = {str(r) for r in rows}
    assert str(ids["b"]) in got and str(ids["c"]) in got
    assert str(ids["a"]) not in got, "a signed up before the cutoff"
    assert len(limited) == 1
