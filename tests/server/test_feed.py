"""The feed carries class blocks and deadlines, per student, behind a
secret that rotation invalidates."""
import base64
import json
import os
import uuid
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from studybuddy_server import auth, crypto, feed
from studybuddy_server.app import Deps, create_app
from studybuddy_server.db import student_scope
from studybuddy_server.settings import ServerSettings

EXTRACT = {
    "course_name": "Physics I", "components": [], "key_dates": [],
    "meeting_times": [{"days": ["MO", "WE"], "start": "10:00", "end": "11:15", "room": "F401"}],
    "term_start": "2026-08-26", "term_end": "2026-12-18",
}
ASSIGNMENT = {"id": 31, "course_id": 101, "name": "Problem set 1",
              "due_at": "2026-09-30T03:59:00Z", "html_url": "https://yu.instructure.com/a/31"}


def _student_with_course(owner_engine: Engine, app_engine: Engine) -> uuid.UUID:
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        sid = c.execute(text(
            "INSERT INTO students (google_sub, email, university_id) VALUES (:g, 'f@y.edu', :u) "
            "RETURNING id"), {"g": uuid.uuid4().hex, "u": uni}).scalar_one()
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) "
            "VALUES (:u, 101, 'PHY-1021', 'Physics I') "
            "ON CONFLICT (university_id, canvas_course_id) DO UPDATE SET code = EXCLUDED.code "
            "RETURNING id"), {"u": uni}).scalar_one()
        xid = c.execute(text(
            "INSERT INTO course_extracts (course_id, content_hash, payload, extracted_by) "
            "VALUES (:c, :h, :p, 'test') RETURNING id"),
            {"c": course, "h": uuid.uuid4().hex, "p": json.dumps(EXTRACT)}).scalar_one()
        c.execute(text("UPDATE courses SET current_extract_id = :x WHERE id = :c"),
                  {"x": xid, "c": course})
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"),
                  {"s": sid, "c": course})
        c.execute(text(
            "INSERT INTO canvas_snapshots (student_id, endpoint, canvas_id, course_canvas_id, payload) "
            "VALUES (:s, 'assignments', 31, 101, :p)"), {"s": sid, "p": json.dumps(ASSIGNMENT)})
    return sid


def test_feed_has_the_class_block_and_the_deadline(owner_engine, app_engine):
    sid = _student_with_course(owner_engine, app_engine)
    ics = feed.build_ics(app_engine, sid, today=date(2026, 9, 7))
    assert "BEGIN:VEVENT" in ics
    assert "PHY-1021" in ics and "F401" in ics
    assert "Problem set 1" in ics
    assert "RRULE" in ics


def _timetable(app_engine: Engine, sid: uuid.UUID, meetings: list[dict]) -> None:
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO student_facts (student_id, timetable) VALUES (:s, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET timetable = EXCLUDED.timetable"),
                  {"s": sid, "t": json.dumps(meetings)})


def test_the_registrar_timetable_beats_the_syllabus_for_class_blocks(owner_engine, app_engine):
    """Decision 2026-08-28: the registrar is the schedule. The hosted feed
    used the extract alone until 2026-09-16, so a submitted timetable
    changed nothing on the calendar."""
    sid = _student_with_course(owner_engine, app_engine)
    _timetable(app_engine, sid, [{"course_code": "PHY-1021-261", "days": ["TU", "TH"], "start": "13:00",
                                  "end": "14:15", "room": "Belfer 218", "label": None, "credits": 4}])
    ics = feed.build_ics(app_engine, sid, today=date(2026, 9, 7))
    assert "Belfer 218" in ics and "BYDAY=TU,TH" in ics
    assert "F401" not in ics and "BYDAY=MO,WE" not in ics
    assert "Problem set 1" in ics


def test_a_course_with_no_extract_still_gets_class_blocks_from_the_timetable(owner_engine, app_engine):
    """Four of student U's five courses had no extract; his Claude had read the
    registrar. Term bounds come from the university's calendar file, and a
    Zman-term course stops on the UTS last class day."""
    sid = _student_with_course(owner_engine, app_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        term = c.execute(text("INSERT INTO terms (university_id, name) VALUES (:u, 'Zman Stav (Fall) 2026') "
                              "ON CONFLICT (university_id, name) DO UPDATE SET name = EXCLUDED.name RETURNING id"),
                         {"u": uni}).scalar_one()
        course = c.execute(text(
            "INSERT INTO courses (university_id, term_id, canvas_course_id, code, name) "
            "VALUES (:u, :t, 102, 'TAL-3003', 'Talmud') "
            "ON CONFLICT (university_id, canvas_course_id) DO UPDATE SET code = EXCLUDED.code, term_id = EXCLUDED.term_id "
            "RETURNING id"), {"u": uni, "t": term}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    _timetable(app_engine, sid, [{"course_code": "TAL-3003-BM3", "days": ["MO", "TU", "WE", "TH"],
                                  "start": "09:00", "end": "11:45", "room": "Furst 501"}])
    events = feed.events_for(app_engine, sid, today=date(2026, 9, 7))
    tal = [e for e in events if e.summary.startswith("TAL-3003")]
    assert len(tal) == 1 and tal[0].location == "Furst 501"
    assert tal[0].rrule and "BYDAY=MO,TU,WE,TH" in tal[0].rrule and "UNTIL=20261217" in tal[0].rrule
    assert tal[0].start.date() >= date(2026, 8, 31)
    ics = feed.build_ics(app_engine, sid, today=date(2026, 9, 7))
    assert "Furst 501" in ics and "F401" in ics, "the syllabus course keeps its own block"


def test_an_inactive_enrolment_is_out_of_the_feed(owner_engine, app_engine):
    sid = _student_with_course(owner_engine, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET active = false WHERE student_id = :s"), {"s": sid})
    assert "BEGIN:VEVENT" not in feed.build_ics(app_engine, sid, today=date(2026, 9, 7))


def test_secret_is_hashed_rotates_and_is_private(owner_engine, app_engine):
    a = _student_with_course(owner_engine, app_engine)
    assert not feed.has_feed(app_engine, a)
    first = feed.rotate_secret(app_engine, a)
    assert feed.has_feed(app_engine, a)
    assert feed.student_for(app_engine, first) == a
    with owner_engine.connect() as c:
        stored = c.execute(text("SELECT secret_hash FROM feeds WHERE student_id = :a"),
                           {"a": a}).scalar_one()
    assert stored != first and first not in stored
    second = feed.rotate_secret(app_engine, a)
    assert second != first
    assert feed.student_for(app_engine, first) is None
    assert feed.student_for(app_engine, second) == a
    b = _student_with_course(owner_engine, app_engine)
    with student_scope(app_engine, b) as c:
        assert c.execute(text("SELECT count(*) FROM feeds")).scalar_one() == 0


def test_a_deleted_or_expired_account_has_no_feed(owner_engine, app_engine):
    a = _student_with_course(owner_engine, app_engine)
    secret = feed.rotate_secret(app_engine, a)
    for state in ("expired", "deleted"):
        with owner_engine.begin() as c:
            c.execute(text("UPDATE students SET state = :st WHERE id = :a"), {"st": state, "a": a})
        assert feed.student_for(app_engine, secret) is None


@pytest.fixture
def client(app_engine: Engine, migrated_db):
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    settings = ServerSettings(database_url=migrated_db["app"], base_url="http://testserver",
                              google_client_id="c", google_client_secret="s",
                              master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="c",
                              secure_cookies=False)
    deps = Deps(settings=settings, engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "x@y.edu", None))
    return TestClient(create_app(deps), follow_redirects=False)


def test_feed_url_serves_ics_and_a_wrong_secret_is_404(client, owner_engine, app_engine):
    sid = _student_with_course(owner_engine, app_engine)
    secret = feed.rotate_secret(app_engine, sid)
    r = client.get(f"/feed/{secret}.ics")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/calendar")
    assert "Problem set 1" in r.text
    assert client.get("/feed/nope.ics").status_code == 404


def test_creating_the_feed_records_the_milestone(owner_engine, app_engine):
    from studybuddy_server import milestones
    a = _student_with_course(owner_engine, app_engine)
    feed.rotate_secret(app_engine, a)
    feed.rotate_secret(app_engine, a)
    assert list(milestones.reached(app_engine, a)) == ["feed_added"]


def test_one_press_sends_the_browser_to_the_calendar_app_with_a_fresh_secret(owner_engine, app_engine, migrated_db):
    """Decision 2026-09-16: the secret goes to the app and is displayed
    nowhere; a press for the other app rotates, so the first stops."""
    from urllib.parse import quote
    assert feed.add_url("https://studybuddy.example", "s3cret", "apple") == "webcal://studybuddy.example/feed/s3cret.ics"
    # webcal, not https: Google Calendar opens its Add calendar dialog only
    # for a webcal cid, and ignores an https one (tested live 2026-09-29).
    assert feed.add_url("https://studybuddy.example", "s3cret", "google") == \
        "https://calendar.google.com/calendar/r?cid=" + quote("webcal://studybuddy.example/feed/s3cret.ics", safe="")
    with pytest.raises(ValueError):
        feed.add_url("https://studybuddy.example", "s", "outlook")
    raw = "k1:" + base64.b64encode(os.urandom(32)).decode()
    settings = ServerSettings(database_url=migrated_db["app"], base_url="http://testserver",
                              google_client_id="c", google_client_secret="s",
                              master_keys=crypto.MasterKeys.from_env(raw), csrf_secret="csrf-secret",
                              secure_cookies=False)
    deps = Deps(settings=settings, engine=app_engine,
                verify=lambda code, uri: auth.GoogleIdentity(uuid.uuid4().hex, "f@y.edu", "F"))
    client = TestClient(create_app(deps), follow_redirects=False)
    client.get("/auth/google")
    client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}")
    csrf = auth.csrf_token("csrf-secret", client.cookies.get(auth.COOKIE))
    r = client.post("/feed/add", data={"app": "apple", "csrf": csrf})
    assert r.status_code == 303 and r.headers["location"].startswith("webcal://testserver/feed/")
    first = r.headers["location"].rsplit("/", 1)[1].removesuffix(".ics")
    assert feed.student_for(app_engine, first) is not None
    r = client.post("/feed/add", data={"app": "google", "csrf": csrf})
    assert r.status_code == 303 and r.headers["location"].startswith("https://calendar.google.com/calendar/r?cid=")
    assert feed.student_for(app_engine, first) is None          # rotated: the first subscription stops
    assert client.post("/feed/add", data={"app": "outlook", "csrf": csrf}).status_code == 400
    assert client.post("/feed/add", data={"app": "apple"}).status_code == 403
