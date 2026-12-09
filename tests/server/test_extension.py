"""The Canvas extension (decision 2026-10-12): a school that forbids tokens
is read by the student's own browser. Its listing drives the ordinary
night through a replay client, it asks only for the files StudyBuddy has not
read, it binds one Canvas user at one school, and what it sent stays the
student's own: no pooled material, no renamed course."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import auth, extension, helper, ingest, jobs, nightly, pulse, staging
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import _csrf, _sign_in, client  # noqa: F401  (client is a fixture)

TERM = {"id": 77, "name": "Fall 2026"}
USER = 5150


def _files(cid):
    return [
        {"id": cid * 10 + 1, "display_name": "Ch 2 slides.pdf", "url": f"https://yu.instructure.com/files/{cid}1",
         "updated_at": "2026-09-01T10:00:00Z", "size": 10},
        {"id": cid * 10 + 2, "display_name": "Chapter 3.pptx", "url": f"https://yu.instructure.com/files/{cid}2",
         "updated_at": "2026-09-03T10:00:00Z", "size": 12},
    ]


def _snapshot(cid, name="Physics I", user=USER, origin="https://yu.instructure.com"):
    return extension.Snapshot.model_validate({
        "origin": origin, "user_id": user, "ticket": 1,
        "courses": [{"course": {"id": cid, "name": name, "course_code": "PHY-1021", "term": TERM},
                     "files": _files(cid), "modules": [], "assignments": [], "assignment_groups": [],
                     "announcements": []}]})


def _student(owner_engine):
    with owner_engine.begin() as c:
        return c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'x@y.edu') RETURNING id"),
                         {"g": uuid.uuid4().hex}).scalar_one()


@pytest.fixture
def fake_extract(monkeypatch):
    def fake(name, data, untrusted=False):
        assert untrusted, "the extension's bytes are read as an upload is, bounded"
        return f"text of {name}: {data.decode()}"
    monkeypatch.setattr(staging, "extract_text", fake)


def _cid():
    return 700000 + uuid.uuid4().int % 90000


def _send_all(app_engine, sid, want):
    for w in want:
        extension.take_file(app_engine, sid, w["id"], w["key"], f"bytes {w['id']}".encode())


def _pick_school(client, app_engine, slug="yu"):
    """Give the signed-in browser a school, so Connect hands over a Canvas address rather than the chooser
    (incident 2026-10-22: a no-school student gets the chooser, never a token with an empty origin)."""
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = :g) "
                       "WHERE id = :s"), {"g": slug, "s": sid})
    return sid


def test_the_listing_links_the_account_and_asks_for_its_lecture_files(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    want = extension.take_snapshot(app_engine, sid, _snapshot(cid))
    assert sorted(w["id"] for w in want) == [cid * 10 + 1, cid * 10 + 2]
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT canvas_user_id, canvas_token FROM student_secrets WHERE student_id = :s"),
                        {"s": sid}).one()
    assert row.canvas_user_id == USER and row.canvas_token is None
    assert extension.uses_extension(app_engine, sid)
    _send_all(app_engine, sid, want)
    assert extension.take_snapshot(app_engine, sid, _snapshot(cid)) == [], "files sent are not asked for again"


def test_another_canvas_user_or_school_is_refused(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    extension.take_snapshot(app_engine, sid, _snapshot(cid))
    with pytest.raises(extension.Refused, match="not the Canvas account"):
        extension.take_snapshot(app_engine, sid, _snapshot(cid, user=USER + 1))
    with pytest.raises(extension.Refused, match="does not work with"):
        extension.take_snapshot(app_engine, sid, _snapshot(cid, origin="https://evil.example"))


def test_only_a_listed_file_is_taken(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    extension.take_snapshot(app_engine, sid, _snapshot(cid))
    with pytest.raises(extension.Refused, match="not in your latest"):
        extension.take_file(app_engine, sid, 999, "k", b"x")


def test_the_replayed_listing_stages_notes_and_pools_nothing(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, _snapshot(cid)))
    client = extension.ReplayClient(app_engine, sid)
    report = ingest.ingest(app_engine, sid, client)
    assert report.courses == 1
    count, notes = staging.stage_notes(app_engine, sid, client)
    assert count == 2 and notes == []
    with student_scope(app_engine, sid) as c:
        briefs = {r.title: r.brief for r in c.execute(text(
            "SELECT title, brief FROM work_items WHERE student_id = :s AND kind = 'notes'"), {"s": sid})}
        kept = c.execute(text("SELECT count(*) FROM extension_files WHERE student_id = :s AND text IS NOT NULL"),
                         {"s": sid}).scalar()
    assert set(briefs) == {"PHY-1021: Chapter 2", "PHY-1021: Chapter 3"}
    assert briefs["PHY-1021: Chapter 2"]["materials"][0]["text"] == f"text of Ch 2 slides.pdf: bytes {cid * 10 + 1}"
    assert kept == 2
    with shared_scope(app_engine) as c:
        pooled = c.execute(text("SELECT count(*) FROM course_materials m JOIN courses co ON co.id = m.course_id "
                                "WHERE co.canvas_course_id = :c"), {"c": cid}).scalar()
    assert pooled == 0, "the student's own files never reach a classmate's notes"


def test_a_listing_never_renames_a_shared_course(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug = 'yu'")).scalar_one()
        c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                       "VALUES (:u, :c, 'PHY-1021', 'Physics I')"), {"u": uni, "c": cid})
    extension.take_snapshot(app_engine, sid, _snapshot(cid, name="Renamed by a student"))
    ingest.ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT name FROM courses WHERE canvas_course_id = :c"), {"c": cid}).scalar() == "Physics I"


def test_the_night_runs_on_the_replay_without_a_model(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, _snapshot(cid)))

    class NoModel:
        def __getattr__(self, name):
            raise AssertionError("the extension's night asks no server model")

    r = nightly.run_night(app_engine, sid, extension.ReplayClient(app_engine, sid), NoModel())
    assert r.failed_step in (None, "careers"), r
    assert r.staged >= 2


def test_an_extension_error_is_recorded_with_the_sites_page_errors(client, app_engine):  # noqa: F811
    """The extension's failures land in client_errors, under its own agent, so the admin's error count
    sees the extension as it sees the dashboard's pages. Behind the helper token; a message is required."""
    _sign_in(client)
    _pick_school(client, app_engine)
    token = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)}).text \
        .split("name=studybuddy-extension-token content='")[1].split("'")[0]
    hdr = {"Authorization": f"Bearer {token}"}
    assert client.post("/canvas/ext/error", json={"message": "Canvas said 500; nothing was sent."},
                       headers=hdr).status_code == 204
    assert client.post("/canvas/ext/error", json={"message": "  "}, headers=hdr).status_code == 400
    assert client.post("/canvas/ext/error", json={"message": "x"}).status_code == 401, "no token"
    sid = helper.bearer_student(app_engine, hdr["Authorization"])
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT message, agent FROM client_errors WHERE student_id = :s"), {"s": sid}).all()
    assert len(rows) == 1 and rows[0].agent == "Canvas extension" and "500" in rows[0].message


def test_the_extension_error_cap_bounds_the_rows(client, app_engine, monkeypatch):  # noqa: F811
    """A loop in the extension cannot flood the table: record_error's per-student daily cap holds it,
    the same cap the page's /client-error answers to."""
    _sign_in(client)
    _pick_school(client, app_engine)
    token = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)}).text \
        .split("name=studybuddy-extension-token content='")[1].split("'")[0]
    hdr = {"Authorization": f"Bearer {token}"}
    monkeypatch.setattr(pulse, "ERRORS_A_DAY", 2)
    for n in range(4):
        assert client.post("/canvas/ext/error", json={"message": f"error {n}"}, headers=hdr).status_code == 204
    sid = helper.bearer_student(app_engine, hdr["Authorization"])
    with student_scope(app_engine, sid) as c:
        kept = c.execute(text("SELECT count(*) FROM client_errors WHERE student_id = :s"), {"s": sid}).scalar_one()
    assert kept == 2, "the day's cap bounds what is stored"


def test_a_run_is_queued_for_an_extension_student(owner_engine, app_engine):
    sid = _student(owner_engine)
    assert not jobs.request_now(app_engine, sid), "no token and no listing: nothing that can succeed"
    extension.take_snapshot(app_engine, sid, _snapshot(_cid()))
    assert jobs.request_now(app_engine, sid)


def _ingest_job(owner_engine, sid):
    with owner_engine.begin() as c:
        return c.execute(text("SELECT status, attempts FROM jobs WHERE student_id = :s AND kind = 'ingest'"),
                         {"s": sid}).mappings().all()


def test_a_landed_listing_queues_one_ingest_rearmed_once_done(owner_engine, app_engine):
    """Freshness spec v0.2 §0: a send after today's run is still read, by ingest alone; one queued at a time."""
    sid = _student(owner_engine)
    assert not jobs.request_ingest(app_engine, sid), "no listing: nothing to ingest"
    extension.take_snapshot(app_engine, sid, _snapshot(_cid()))
    assert jobs.request_ingest(app_engine, sid)
    assert not jobs.request_ingest(app_engine, sid), "one already queued reads the latest listing when it starts"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE jobs SET status = 'done', attempts = 1, created_at = now() - interval '9 hours' "
                       "WHERE student_id = :s AND kind = 'ingest'"), {"s": sid})
    assert jobs.request_ingest(app_engine, sid), "a finished ingest is armed again by the next send"
    assert [dict(r) for r in _ingest_job(owner_engine, sid)] == [{"status": "queued", "attempts": 0}]
    with owner_engine.begin() as c:
        age = c.execute(text("SELECT now() - created_at FROM jobs WHERE student_id = :s AND kind = 'ingest'"),
                        {"s": sid}).scalar()
    assert age.total_seconds() < 60, "re-armed is queued now: the 07:00 check must not read it as a 9h backlog"
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token) VALUES (:s, :t) "
                       "ON CONFLICT (student_id) DO UPDATE SET canvas_token = EXCLUDED.canvas_token"),
                  {"s": sid, "t": b"\x01token"})
        c.execute(text("UPDATE jobs SET status = 'done' WHERE student_id = :s"), {"s": sid})
    assert not jobs.request_ingest(app_engine, sid), "a token student is read by the night, never the replay"


def test_an_ingest_reads_the_listing_without_opening_a_night(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, _snapshot(cid)))
    r = nightly.run_ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    assert r.status == "ok", r
    with owner_engine.begin() as c:
        kinds = c.execute(text("SELECT kind, status FROM runs WHERE student_id = :s"), {"s": sid}).all()
        synced = c.execute(text("SELECT count(*) FROM canvas_snapshots WHERE student_id = :s "
                                "AND course_canvas_id = :c"), {"s": sid, "c": cid}).scalar()
        staged = c.execute(text("SELECT count(*) FROM work_items WHERE student_id = :s"), {"s": sid}).scalar()
    assert [tuple(k) for k in kinds] == [("ingest", "ok")], "its own run row, never one the night's checks count"
    assert synced > 0, "the course's last-synced stamp moves"
    assert staged == 0, "ingest only: staging and extraction keep the night's cadence"


def test_the_routes_connect_and_take_a_listing(client, app_engine):  # noqa: F811
    _sign_in(client)
    _pick_school(client, app_engine)
    assert client.post("/canvas/ext/snapshot", json={}).status_code == 401
    page = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    token = page.text.split("name=studybuddy-extension-token content='")[1].split("'")[0]
    auth = {"Authorization": f"Bearer {token}"}
    cid = _cid()
    r = client.post("/canvas/ext/snapshot", content=_snapshot(cid).model_dump_json(), headers=auth)
    assert r.status_code == 200, r.text
    want = r.json()["want"]
    assert len(want) == 2
    first = f"/canvas/ext/file/{want[0]['id']}?key={want[0]['key']}"
    assert client.post(first, content=b"pdf", headers=auth).json() == {"ok": True}
    assert client.post("/canvas/ext/file/1?key=k", content=b"pdf", headers=auth).status_code == 400
    big = b"%PDF" + b"x" * 3_000_000          # past the usual 2 MB ceiling: a lecture deck
    assert client.post(first, content=big, headers=auth).json() == {"ok": True}
    assert client.post(first, content=big).status_code == 413, "no token, no large body"
    assert client.post(first, content=big, headers={"Authorization": "Bearer nope"}).status_code == 413
    assert client.post("/canvas/ext/run", headers=auth).json() == {"queued": True, "ingest": False}
    # Today's run is queued: the next send is read by ingest alone (freshness spec v0.2 §0).
    assert client.post("/canvas/ext/run", headers=auth).json() == {"queued": False, "ingest": True}
    sid = helper.bearer_student(app_engine, auth["Authorization"])
    assert extension.uses_extension(app_engine, sid)


def test_files_of_a_finished_course_are_not_asked_for(owner_engine, app_engine):
    sid, cid, old = _student(owner_engine), _cid(), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"].append({**snap["courses"][0], "course": {"id": old, "name": "Old", "course_code": "OLD-1",
                                                              "term": {"id": 12, "name": "Fall 2021"}},
                            "files": _files(old)})
    want = extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    assert {w["course"] for w in want} == {cid}



def test_an_empty_listing_is_refused_not_taken_as_no_classes(owner_engine, app_engine):
    sid = _student(owner_engine)
    with pytest.raises(extension.Refused, match="no classes"):
        extension.take_snapshot(app_engine, sid, extension.Snapshot(origin="https://yu.instructure.com",
                                                                    user_id=USER, courses=[]))


def test_bytes_of_an_older_revision_are_refused(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    old = extension.take_snapshot(app_engine, sid, _snapshot(cid))[0]
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["files"][0]["updated_at"] = "2026-09-20T10:00:00Z"     # edited on Canvas since
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    with pytest.raises(extension.Refused, match="changed on Canvas"):
        extension.take_file(app_engine, sid, old["id"], old["key"], b"old bytes")


def test_module_and_syllabus_page_files_are_asked_for_and_syllabus_bytes_kept(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    syllabus = {"id": cid * 10 + 7, "display_name": "Course Syllabus.pdf", "url": f"https://yu.instructure.com/files/{cid}7",
                "updated_at": "2026-08-20T10:00:00Z", "size": 30}
    page_link = {"id": cid * 10 + 8, "display_name": "Policies.pdf", "url": f"https://yu.instructure.com/files/{cid}8",
                 "updated_at": "2026-08-20T10:00:00Z", "size": 31}
    snap["courses"][0]["course"]["syllabus_body"] = f"<a href='/courses/{cid}/files/{cid * 10 + 8}'>policies</a>"
    snap["courses"][0]["module_files"] = [syllabus, page_link]
    want = extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    assert {syllabus["id"], page_link["id"]} <= {w["id"] for w in want}
    _send_all(app_engine, sid, want)
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)
    again = extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    assert again == [], "kept bytes are not asked for again"
    with student_scope(app_engine, sid) as c:
        kept = c.execute(text("SELECT data IS NOT NULL FROM extension_files WHERE student_id = :s "
                              "AND canvas_file_id = :f"), {"s": sid, "f": syllabus["id"]}).scalar()
    assert kept, "the syllabus search opens the file every night"


def test_the_mock_exams_read_the_students_own_slides(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, _snapshot(cid)))
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)
    with student_scope(app_engine, sid) as c:
        rows = c.execute(text("SELECT kind, filename, posted_on, course_id FROM extension_files "
                              "WHERE student_id = :s AND text IS NOT NULL"), {"s": sid}).all()
    assert {r.kind for r in rows} == {"slides"} and all(r.course_id and r.posted_on for r in rows)


def test_an_extension_student_is_in_the_nightly_batch(owner_engine, app_engine):
    sid = _student(owner_engine)
    assert sid not in nightly.linked_students(app_engine)
    extension.take_snapshot(app_engine, sid, _snapshot(_cid()))
    assert sid in nightly.linked_students(app_engine)



def test_a_file_past_the_cap_is_never_asked_for(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["files"][0]["size"] = staging.MAX_MATERIAL_BYTES + 1
    want = extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    assert [w["id"] for w in want] == [cid * 10 + 2]


def test_a_page_linked_file_in_the_listing_keeps_its_bytes(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    linked = snap["courses"][0]["files"][0]                  # a lecture file the syllabus page also links
    snap["courses"][0]["course"]["syllabus_body"] = f"<a href='/courses/{cid}/files/{linked['id']}'>x</a>"
    s = extension.Snapshot.model_validate(snap)
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, s))
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)              # reads its text
    extension.take_snapshot(app_engine, sid, s)                # the next day's housekeeping
    assert client.session.get(linked["url"]).content, "the syllabus search can still open it"


def test_a_syllabus_found_in_the_students_own_files_is_staged(owner_engine, app_engine, monkeypatch):
    sid, cid = _student(owner_engine), _cid()
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, _snapshot(cid)))
    from studybuddy_server import extraction
    monkeypatch.setattr(extraction, "find_syllabus", lambda *a: ("AI policy: no AI.", {"id": 1, "display_name": "S.pdf"}))
    staged = {}
    monkeypatch.setattr(staging, "stage_syllabus", lambda engine, s, found: staged.update(found) or len(found))
    nightly.run_night(app_engine, sid, extension.ReplayClient(app_engine, sid), None)
    assert list(staged.values()) == ["AI policy: no AI."]


def test_files_that_never_arrive_go_to_the_back_of_the_line(owner_engine, app_engine, monkeypatch):
    monkeypatch.setattr(extension, "MAX_WANT", 1)
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid)
    first = extension.take_snapshot(app_engine, sid, snap)          # asked for, never sent
    second = extension.take_snapshot(app_engine, sid, snap)
    assert first[0]["id"] != second[0]["id"], "every file is asked for in turn"
    _send_all(app_engine, sid, second)
    assert extension.take_snapshot(app_engine, sid, snap)[0]["id"] == first[0]["id"]


def test_studybuddy_names_this_terms_courses_before_any_detail_is_read(client, app_engine):  # noqa: F811
    _sign_in(client)
    _pick_school(client, app_engine)
    page = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    token = page.text.split("name=studybuddy-extension-token content='")[1].split("'")[0]
    courses = [{"id": 1, "name": "Now", "term": TERM}, {"id": 2, "name": "Old", "term": {"id": 12, "name": "Fall 2021"}}]
    r = client.post("/canvas/ext/courses", json={"courses": courses}, headers={"Authorization": f"Bearer {token}"})
    assert r.json() == {"current": [1], "remembered": {}}
    assert client.post("/canvas/ext/courses", json={"courses": courses}).status_code == 401


def test_a_listing_with_no_term_is_refused_not_a_server_error(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["course"]["term"] = None
    with pytest.raises(extension.Refused, match="this term"):
        extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))


def test_a_denied_files_listing_keeps_the_students_material(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, _snapshot(cid)))
    denied = _snapshot(cid).model_dump()
    denied["courses"][0]["files"] = None                     # Canvas refused Files today
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(denied))
    with student_scope(app_engine, sid) as c:
        kept = c.execute(text("SELECT count(*) FROM extension_files WHERE student_id = :s AND data IS NOT NULL"),
                         {"s": sid}).scalar()
    assert kept == 2, "as the night keeps yesterday's listing, the files stay"
    gone = _snapshot(cid).model_dump()
    gone["courses"][0]["files"] = []                          # read, and really empty now
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(gone))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM extension_files WHERE student_id = :s"), {"s": sid}).scalar() == 0


def test_a_refused_module_list_keeps_yesterdays(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["modules"] = [{"id": 9, "name": "Week 1", "items": []}]
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    ingest.ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    snap["courses"][0]["modules"] = None                       # Canvas refused Modules today
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    report = ingest.ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    assert any("modules unavailable" in n for n in report.notes)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM canvas_snapshots WHERE student_id = :s AND endpoint = 'modules'"),
                         {"s": sid}).scalar() == 1


def test_the_courses_own_grading_scale_is_the_students_not_the_shared_courses(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["settings"] = {"grading_standard_enabled": True, "grading_standard_id": 5}
    snap["courses"][0]["grading_standards"] = [{"id": 5, "grading_scheme": [{"name": "A", "value": 0.9},
                                                                            {"name": "B", "value": 0.8}]}]
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    ingest.ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        mine, shared = c.execute(text(
            "SELECT e.grading_scale, co.grading_scale FROM enrolments e JOIN courses co ON co.id = e.course_id "
            "WHERE e.student_id = :s"), {"s": sid}).one()
    assert mine == [["A", 90.0], ["B", 80.0]] and shared is None


def test_a_refused_assignment_groups_list_keeps_yesterdays(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["assignment_groups"] = [{"id": 3, "name": "Homework", "group_weight": 40}]
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    ingest.ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    snap["courses"][0]["assignment_groups"] = None
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    ingest.ingest(app_engine, sid, extension.ReplayClient(app_engine, sid))
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM canvas_snapshots WHERE student_id = :s "
                              "AND endpoint = 'assignment_groups'"), {"s": sid}).scalar() == 1


def test_a_syllabus_never_sent_is_passed_over_not_fatal(owner_engine, app_engine):
    from studybuddy.extract.syllabus import fetch_syllabus_text
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    big = {"id": cid * 10 + 9, "display_name": "Syllabus.pdf", "url": f"https://yu.instructure.com/files/{cid}9",
           "updated_at": "2026-08-20T10:00:00Z", "size": staging.MAX_MATERIAL_BYTES + 1}
    snap["courses"][0]["files"].append(big)
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    assert fetch_syllabus_text(extension.ReplayClient(app_engine, sid), str(cid)) is None   # no page, nothing else


def test_a_token_night_clears_the_extensions_grading_scale(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["settings"] = {"grading_standard_enabled": True, "grading_standard_id": 5}
    snap["courses"][0]["grading_standards"] = [{"id": 5, "grading_scheme": [{"name": "A", "value": 0.9}]}]
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    replay = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, replay)

    class Token:                                     # the token's client: same Canvas user, not private
        settings = replay.settings
        private = False
        def __getattr__(self, name):
            return getattr(replay, name)
    ingest.ingest(app_engine, sid, Token())
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT grading_scale FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar() is None


def test_an_unnamed_syllabus_in_the_students_own_files_is_found_by_them_alone(owner_engine, app_engine, monkeypatch):
    from studybuddy.extract.syllabus import SYLLABUS_MARKERS
    body = ("Course overview. " + " ".join(SYLLABUS_MARKERS) + " ") * 40
    monkeypatch.setattr(staging, "extract_text", lambda name, data, untrusted=False: body)
    sid, other, cid = _student(owner_engine), _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["files"] = [{"id": cid * 10 + 3, "display_name": "Chapter 1 IDS-3000 Fall 2026.docx",
                                    "url": f"https://yu.instructure.com/files/{cid}3",
                                    "updated_at": "2026-08-20T10:00:00Z", "size": 40}]
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap)))
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)             # reads the file's text, privately
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar()
    found = extension.syllabus_from_private(app_engine, sid, course)
    assert found and found[0] == body
    assert extension.syllabus_from_private(app_engine, other, course) is None, "never another student's"


def test_pooled_text_of_another_course_does_not_count_as_sent(owner_engine, app_engine):
    sid, cid, elsewhere = _student(owner_engine), _cid(), _cid()
    f = _files(cid)[0]
    with owner_engine.begin() as c:                  # the same file key, pooled under some other course
        uni = c.execute(text("SELECT id FROM universities WHERE slug = 'yu'")).scalar_one()
        other = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                               "VALUES (:u, :c, 'X-1', 'x') RETURNING id"), {"u": uni, "c": elsewhere}).scalar_one()
        c.execute(text("INSERT INTO course_materials (course_id, canvas_file_id, filename, kind, content_hash, text) "
                       "VALUES (:c, :f, 'x', 'slides', :h, 't')"), {"c": other, "f": f["id"], "h": staging._file_key(f)})
    want = extension.take_snapshot(app_engine, sid, _snapshot(cid))
    assert f["id"] in {w["id"] for w in want}


def test_the_private_syllabus_search_prefers_the_newest(owner_engine, app_engine, monkeypatch):
    from studybuddy.extract.syllabus import SYLLABUS_MARKERS
    texts = {}
    monkeypatch.setattr(staging, "extract_text", lambda name, data, untrusted=False: texts[name])
    sid, cid = _student(owner_engine), _cid()
    old, new = ("Old " + " ".join(SYLLABUS_MARKERS) + " ") * 40, ("New " + " ".join(SYLLABUS_MARKERS) + " ") * 40
    texts.update({"Chapter 1 a.docx": old, "Chapter 2 b.docx": new})
    snap = _snapshot(cid).model_dump()
    snap["courses"][0]["files"] = [
        {"id": cid * 10 + 3, "display_name": "Chapter 1 a.docx", "url": f"https://yu.instructure.com/files/{cid}3",
         "updated_at": "2025-08-20T10:00:00Z", "size": 40},
        {"id": cid * 10 + 4, "display_name": "Chapter 2 b.docx", "url": f"https://yu.instructure.com/files/{cid}4",
         "updated_at": "2026-08-20T10:00:00Z", "size": 41}]
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap)))
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)
    with student_scope(app_engine, sid) as c:
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar()
    assert extension.syllabus_from_private(app_engine, sid, course)[0] == new


def test_connect_asks_first_then_hands_over_the_schools_canvas_and_follows_the_send(client, app_engine, owner_engine):  # noqa: F811
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with owner_engine.begin() as c:                  # a student whose school StudyBuddy knows
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = 'yu') "
                       "WHERE id = :s"), {"s": sid})
    page = client.get("/canvas/ext/connect").text
    assert "Connect Chrome to StudyBuddy?" in page and "It never sees" in page and "yu.instructure.com" in page
    done = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert "name=studybuddy-canvas-origin content='https://yu.instructure.com'" in done.text
    assert "Reading your Canvas" in done.text and "extension-connect.js" in done.text
    assert client.get("/canvas/ext/status").json()["at"] is None
    token = done.text.split("name=studybuddy-extension-token content='")[1].split("'")[0]
    client.post("/canvas/ext/snapshot", content=_snapshot(_cid()).model_dump_json(),
                headers={"Authorization": f"Bearer {token}"})
    s = client.get("/canvas/ext/status").json()
    assert s["at"] and s["classes"] == [{"code": "PHY-1021", "name": "Physics I"}] and s["files"] == 0
    # The page knows this connection's listing by the token it handed over, never by a clock (walk 2026-11-27,
    # Codex pass 1), and then goes back to setup on its own.
    conn = done.text.split("name=studybuddy-connection content='")[1].split("'")[0]
    assert len(conn) == 16 and s["via"] == conn
    again = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert again.text.split("name=studybuddy-connection content='")[1].split("'")[0] != conn, "a new Connect, a new one"
    assert "action='/chat/open'" in done.text and "data-go" not in done.text, "no chat yet: the three chats (2026-11-27)"


def test_a_no_school_student_connecting_gets_the_chooser_not_a_token(client, app_engine):  # noqa: F811
    """Incident 2026-10-22: a student who never chose a school pressed Connect Chrome and the extension stopped
    on an empty Canvas address. Connect must offer the school chooser instead, and issue no helper token."""
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    get = client.get("/canvas/ext/connect")
    assert get.status_code == 200 and "Choose your school" in get.text and "/canvas/ext/school" in get.text
    assert "studybuddy-extension-token" not in get.text and "studybuddy-canvas-origin content=''" not in get.text
    post = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert post.status_code == 200 and "Choose your school" in post.text
    assert "studybuddy-extension-token" not in post.text and "studybuddy-canvas-origin content=''" not in post.text
    # The chooser is a name search over the ~1700 seeded schools (migration 0138), not a wall of radios:
    # Yeshiva is what the search offers, and only a school with a Canvas address is offered.
    found = client.get("/canvas/ext/school", params={"school": "Yeshiva"})
    assert found.status_code == 200 and "Yeshiva University" in found.text
    assert helper.live_count(app_engine, sid) == 0, "no helper token until a school exists"


def test_choosing_a_school_then_connecting_hands_over_its_canvas(client, app_engine):  # noqa: F811
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    set_ = client.post("/canvas/ext/school", data={"csrf": _csrf(client), "university": "yu"})
    assert set_.status_code == 303 and set_.headers["location"] == "/canvas/ext/connect"
    assert helper.live_count(app_engine, sid) == 0, "choosing a school alone issues no token"
    done = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert "name=studybuddy-canvas-origin content='https://yu.instructure.com'" in done.text
    assert "studybuddy-extension-token" in done.text and "Reading your Canvas" in done.text
    assert helper.live_count(app_engine, sid) == 1


def test_an_unsupported_school_is_rejected_with_no_token(client, app_engine):  # noqa: F811
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    r = client.post("/canvas/ext/school", data={"csrf": _csrf(client), "university": "nope"})
    assert r.status_code == 200 and "Choose your school" in r.text and "does not know that school" in r.text
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT university_id FROM students WHERE id = :s"), {"s": sid}).scalar() is None
    assert helper.live_count(app_engine, sid) == 0


def test_a_mistaken_school_can_be_corrected_until_canvas_binds(client, app_engine, owner_engine):  # noqa: F811
    """Codex review: choosing a school must be correctable before a Canvas account is bound, and a university
    with an empty origin must not strand the chooser. Once a listing binds the account, the school is fixed."""
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) "
                       "VALUES ('cu', 'Columbia', 'https://columbia.instructure.com', 'America/New_York') "
                       "ON CONFLICT (slug) DO NOTHING"))
    client.post("/canvas/ext/school", data={"csrf": _csrf(client), "university": "cu"})
    pick = client.get("/canvas/ext/connect?pick=1")       # a re-pick is reachable while nothing is bound
    assert "Choose your school" in pick.text and "studybuddy-extension-token" not in pick.text
    client.post("/canvas/ext/school", data={"csrf": _csrf(client), "university": "yu"})   # corrected
    done = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert "name=studybuddy-canvas-origin content='https://yu.instructure.com'" in done.text
    token = done.text.split("name=studybuddy-extension-token content='")[1].split("'")[0]
    client.post("/canvas/ext/snapshot", content=_snapshot(_cid()).model_dump_json(),
                headers={"Authorization": f"Bearer {token}"})
    client.post("/canvas/ext/school", data={"csrf": _csrf(client), "university": "cu"})   # too late now
    # ?pick is ignored once bound: Connect goes straight to consent, and the school stays yu.
    assert "Connect Chrome to StudyBuddy?" in client.get("/canvas/ext/connect?pick=1").text
    with student_scope(app_engine, sid) as c:
        slug = c.execute(text("SELECT u.slug FROM students s JOIN universities u ON u.id = s.university_id "
                              "WHERE s.id = :s"), {"s": sid}).scalar()
    assert slug == "yu", "a bound school cannot be changed"


def test_an_origin_less_school_does_not_strand_the_chooser(client, app_engine, owner_engine):  # noqa: F811
    """Codex review: a student bound to a university with an empty Canvas origin still sees the chooser and
    their pick of a supported school takes, rather than looping on an UPDATE that matches nothing."""
    _sign_in(client)
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO universities (slug, name, canvas_origin, timezone) "
                       "VALUES ('blank', 'No Canvas U', '', 'America/New_York') ON CONFLICT (slug) DO NOTHING"))
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE students SET university_id = (SELECT id FROM universities WHERE slug = 'blank') "
                       "WHERE id = :s"), {"s": sid})
    assert "Choose your school" in client.get("/canvas/ext/connect").text
    assert "No Canvas U" not in client.get("/canvas/ext/connect").text, "an origin-less school is not offered"
    client.post("/canvas/ext/school", data={"csrf": _csrf(client), "university": "yu"})
    done = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    assert "name=studybuddy-canvas-origin content='https://yu.instructure.com'" in done.text


def test_failure_message_and_next_step_show_on_the_connect_page():
    """Requirement 2: the Reading page carries the hook extension-connect.js fills with the extension's own
    failure words (data-studybuddy-ext-last-message), plus a next step, rather than a silent busy state."""
    from studybuddy_server import connect
    page = connect.extension_reading()
    assert 'id=extmsg' in page and 'data-when=other' in page
    assert "/canvas/ext/connect" in page, "a next step: pick your school again"


def test_the_connect_page_says_where_to_allow_canvas():
    """Not yet allowed to read the school's Canvas (2026-10-24): the page points at the Allow tab the extension
    opened, rather than saying Canvas didn't answer."""
    from studybuddy_server import connect
    page = connect.extension_reading()
    assert "data-when=permission" in page
    assert "Allow" in page


def test_the_connect_page_draws_the_reading_progress():
    """The first send, followed live (2026-10-24): a bar the extension's steps fill, with the step in words."""
    from studybuddy_server import connect
    page = connect.extension_reading()
    assert "role=progressbar" in page and "aria-valuemin=0" in page and "aria-valuemax=100" in page
    assert "id=extstep" in page


def test_signed_out_connect_goes_through_sign_in_and_back(client):  # noqa: F811
    r = client.get("/canvas/ext/connect", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/auth/google?new=1", "the sign-up (2026-11-27)"
    assert "canvas/ext/connect" in r.cookies.get("studybuddy_after_login", "")
    client.get("/auth/google", follow_redirects=False)
    back = client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}",
                      follow_redirects=False)
    assert back.headers["location"] == "/canvas/ext/connect", "sign-in returns to Connect (Codex review)"


def test_setup_offers_only_the_extension(monkeypatch):
    """Decision 2026-11-27: StudyBuddy for Canvas is the only way in, listed or not, Chrome or not."""
    from studybuddy_server import onboarding
    v = onboarding.Setup(email="a@y.edu", state="active", base_url="http://t", hidden="", canvas_user_id=None,
                         canvas_origin="https://yu.instructure.com")
    monkeypatch.setattr(onboarding, "EXTENSION_URL", "")
    assert "Chrome on your computer" in onboarding.canvas_block(v)[2]
    monkeypatch.setattr(onboarding, "EXTENSION_URL", "https://chromewebstore.google.com/detail/studybuddy/x")
    _, _, other = onboarding.canvas_block(v)
    assert "Add StudyBuddy to Chrome" not in other and "Chrome on your computer" in other
    v.chrome = True
    _, _, body = onboarding.canvas_block(v)
    # Add StudyBuddy to Chrome posts to /canvas/ext/add, which sends on to the store (decision 2026-11-26).
    assert "Add StudyBuddy to Chrome" in body and "action='/canvas/ext/add'" in body
    assert "data-ext=connect hidden" in body and "extension-connect.js" in body
    for page in (other, body):
        assert "token" not in page.lower()

def test_chrome_is_told_from_the_user_agent():
    from studybuddy_server.onboarding import is_chrome
    mac = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"
    assert is_chrome(mac) and is_chrome(mac + " Edg/130.0")
    assert not is_chrome("Mozilla/5.0 (Macintosh) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Safari/605.1.15")
    assert not is_chrome("Mozilla/5.0 (X11; Linux x86_64; rv:131.0) Gecko/20100101 Firefox/131.0")
    assert not is_chrome("Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/130.0 Mobile Safari/537.36")
    assert not is_chrome("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0) AppleWebKit/605.1.15 CriOS/130.0 Mobile/15E148")
    assert not is_chrome(None)


def test_a_listing_from_an_older_send_never_replaces_a_newer_one(owner_engine, app_engine):
    sid, cid = _student(owner_engine), _cid()
    older_ticket, newer_ticket = extension.next_ticket(app_engine, sid), extension.next_ticket(app_engine, sid)
    assert newer_ticket == older_ticket + 1, "StudyBuddy's counter, never a browser's clock"
    newer = _snapshot(cid).model_dump() | {"ticket": newer_ticket}
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(newer))
    older = _snapshot(cid, name="Older").model_dump() | {"ticket": older_ticket}
    with pytest.raises(extension.Refused, match="newer Canvas listing"):
        extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(older))
    assert extension._listing(app_engine, sid)["ticket"] == newer_ticket, "the newer listing stays"
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(newer))     # the same send retrying
    no_ticket = _snapshot(cid).model_dump() | {"ticket": None}
    with pytest.raises(extension.Refused, match="out of date"):
        extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(no_ticket))


def test_connecting_again_leaves_one_unused_key_not_a_pile(client, app_engine):  # noqa: F811
    _sign_in(client)
    _pick_school(client, app_engine)
    for _ in range(3):
        client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    sid = auth.resolve(app_engine, client.cookies.get(auth.COOKIE))
    assert helper.live_count(app_engine, sid) == 1


def test_another_browsers_newer_listing_makes_an_older_one_a_quiet_409(client, app_engine):  # noqa: F811
    _sign_in(client)
    _pick_school(client, app_engine)
    page = client.post("/canvas/ext/connect", data={"csrf": _csrf(client)})
    auth_ = {"Authorization": "Bearer " + page.text.split("name=studybuddy-extension-token content='")[1].split("'")[0]}
    first, second = (client.post("/canvas/ext/ticket", headers=auth_).json()["ticket"] for _ in range(2))
    cid = _cid()
    newer = _snapshot(cid).model_dump() | {"ticket": second}
    assert client.post("/canvas/ext/snapshot", json=newer, headers=auth_).status_code == 200
    older = _snapshot(cid).model_dump() | {"ticket": first}
    r = client.post("/canvas/ext/snapshot", json=older, headers=auth_)
    assert r.status_code == 409 and "newer" in r.json()["detail"]


def test_signed_out_connect_with_a_query_still_comes_back(client):  # noqa: F811
    client.get("/canvas/ext/connect?utm_source=store", follow_redirects=False)
    client.get("/auth/google", follow_redirects=False)
    back = client.get(f"/auth/google/callback?code=ok&state={client.cookies.get('studybuddy_oauth_state')}",
                      follow_redirects=False)
    assert back.headers["location"] == "/canvas/ext/connect"


def test_files_on_announcements_are_asked_for_and_staged(owner_engine, app_engine, fake_extract):
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    attached = {"id": cid * 10 + 5, "display_name": "Chapter 4 slides.pdf", "url": f"https://yu.instructure.com/files/{cid}5",
                "updated_at": "2026-09-10T10:00:00Z", "size": 20}
    linked = {"id": cid * 10 + 6, "display_name": "Chapter 5.pdf", "url": f"https://yu.instructure.com/files/{cid}6",
              "updated_at": "2026-09-12T10:00:00Z", "size": 21}
    snap["courses"][0]["announcements"] = [{"id": 1, "title": "Slides", "attachments": [{"id": attached["id"]}],
                                            "message": f"<a href='/courses/{cid}/files/{linked['id']}'>read</a>"}]
    snap["courses"][0]["module_files"] = [attached, linked]
    want = extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap))
    assert {attached["id"], linked["id"]} <= {w["id"] for w in want}
    _send_all(app_engine, sid, want)
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)
    with student_scope(app_engine, sid) as c:
        titles = set(c.execute(text("SELECT title FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())
    assert {"PHY-1021: Chapter 4", "PHY-1021: Chapter 5"} <= titles


def test_an_announcement_file_outlives_its_announcement_and_a_refused_read(owner_engine, app_engine, fake_extract):
    """Codex review 2026-10-26: once read, an announcement's file keeps its bytes and its chapter when the
    announcement leaves the two-week window or Canvas refuses announcements for a day."""
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    extra = {"id": cid * 10 + 5, "display_name": "Chapter 3 extra.pdf", "url": f"https://yu.instructure.com/files/{cid}5",
             "updated_at": "2026-09-04T10:00:00Z", "size": 20}
    snap["courses"][0]["announcements"] = [{"id": 1, "attachments": [{"id": extra["id"]}], "message": ""}]
    snap["courses"][0]["module_files"] = [extra]
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap)))

    def night():
        client = extension.ReplayClient(app_engine, sid)
        ingest.ingest(app_engine, sid, client)
        staging.stage_notes(app_engine, sid, client)
        with student_scope(app_engine, sid) as c:
            return c.execute(text("SELECT source_hash FROM work_items WHERE student_id = :s "
                                  "AND title = 'PHY-1021: Chapter 3'"), {"s": sid}).scalars().all()

    first = night()
    assert len(first) == 1
    for announcements in (None, []):          # refused for a day, then aged out of the window
        later = _snapshot(cid).model_dump()
        later["ticket"] = snap["ticket"] = snap["ticket"] + 1
        later["courses"][0]["announcements"] = announcements
        assert extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(later)) == []
        with student_scope(app_engine, sid) as c:
            kept = c.execute(text("SELECT data IS NOT NULL OR text IS NOT NULL FROM extension_files "
                                  "WHERE student_id = :s AND canvas_file_id = :f"), {"s": sid, "f": extra["id"]}).scalar()
        assert kept, f"announcements {announcements!r}: the file StudyBuddy read is kept"
        assert night() == first, f"announcements {announcements!r}: the chapter is unchanged"


def test_studybuddy_hands_the_extension_its_remembered_files_and_forgets_one_canvas_deleted(owner_engine, app_engine,
                                                                                       fake_extract):
    """Codex review pass 2: a remembered file is asked about again on every send, so an edit is seen and a file
    Canvas now refuses (deleted, or no longer the student's) is forgotten, not kept from memory."""
    sid, cid = _student(owner_engine), _cid()
    snap = _snapshot(cid).model_dump()
    extra = {"id": cid * 10 + 5, "display_name": "Chapter 3 extra.pdf", "url": f"https://yu.instructure.com/files/{cid}5",
             "updated_at": "2026-09-04T10:00:00Z", "size": 20}
    snap["courses"][0]["announcements"] = [{"id": 1, "attachments": [{"id": extra["id"]}], "message": ""}]
    snap["courses"][0]["module_files"] = [extra]
    _send_all(app_engine, sid, extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(snap)))
    client = extension.ReplayClient(app_engine, sid)
    ingest.ingest(app_engine, sid, client)
    staging.stage_notes(app_engine, sid, client)
    assert extension.remembered_ids(app_engine, sid, [cid]) == {str(cid): [extra["id"]]}

    edited = {**extra, "updated_at": "2026-09-20T10:00:00Z", "size": 22}       # edited after the announcement aged out
    later = _snapshot(cid).model_dump()
    later["ticket"] = 2
    later["courses"][0].update(module_files=[edited])
    want = extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(later))
    assert [(w["id"], w["key"]) for w in want] == [(extra["id"], staging._file_key(edited))], "the new revision is asked for"

    signed_out = _snapshot(cid).model_dump()                # missing without a 404 (a 401 or 403): kept
    signed_out["ticket"] = 3
    signed_out["courses"][0]["gone"] = []
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(signed_out))
    assert extension.remembered_ids(app_engine, sid, [cid]) == {str(cid): [extra["id"]]}

    locked = _snapshot(cid).model_dump()                    # Canvas answered 403: kept, but not read tonight
    locked["ticket"] = 4
    locked["courses"][0].update(gone=[], locked=[extra["id"]])
    assert extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(locked)) == []
    replay = extension.ReplayClient(app_engine, sid)
    with pytest.raises(extension.CanvasPermissionError):
        replay.get(f"/api/v1/courses/{cid}/files/{extra['id']}")
    assert extension.remembered_ids(app_engine, sid, [cid]) == {str(cid): [extra["id"]]}

    listed = _snapshot(cid).model_dump()                    # in Files and named locked: Files wins (Codex pass 5)
    listed["ticket"] = 5
    listed["courses"][0].update(files=_files(cid) + [extra], gone=[], locked=[extra["id"]])
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(listed))
    assert extension.ReplayClient(app_engine, sid).get(f"/api/v1/courses/{cid}/files/{extra['id']}")["id"] == extra["id"]

    signed_out["ticket"] = 6
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(signed_out))
    with pytest.raises(extension.CanvasNotFoundError):        # another class never answers for this one's file
        extension.ReplayClient(app_engine, sid).get(f"/api/v1/courses/{cid + 1}/files/{extra['id']}")

    gone = _snapshot(cid).model_dump()
    gone["ticket"] = 7
    gone["courses"][0]["gone"] = [extra["id"]]             # Canvas answered 404: deleted
    extension.take_snapshot(app_engine, sid, extension.Snapshot.model_validate(gone))
    assert extension.remembered_ids(app_engine, sid, [cid]) == {}
    with pytest.raises(Exception):
        extension.ReplayClient(app_engine, sid).get(f"/api/v1/courses/{cid}/files/{extra['id']}")


def test_a_token_student_who_adds_the_extension_moves_to_it(owner_engine, app_engine):
    """Codex pass 6, P1 (decision 2026-11-27): a token student asked for the extension (token lapsing or refused)
    must actually be read through it. The first listing from the same Canvas user retires the stored token, in the
    listing's own transaction, so the night replays the extension's listing from then on."""
    sid, cid = _student(owner_engine), _cid()
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token, canvas_user_id, canvas_expires_on) "
                       "VALUES (:s, :t, :u, current_date + 3)"), {"s": sid, "t": b"\x01token", "u": USER})
    assert not extension.uses_extension(app_engine, sid)
    extension.take_snapshot(app_engine, sid, _snapshot(cid))
    with owner_engine.begin() as c:
        row = c.execute(text("SELECT canvas_token, canvas_expires_on, canvas_user_id FROM student_secrets "
                             "WHERE student_id = :s"), {"s": sid}).one()
    assert row.canvas_token is None and row.canvas_expires_on is None and row.canvas_user_id == USER
    assert extension.uses_extension(app_engine, sid)
    # Another Canvas user's listing is refused before anything changes.
    sid2 = _student(owner_engine)
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO student_secrets (student_id, canvas_token, canvas_user_id) VALUES (:s, :t, :u)"),
                  {"s": sid2, "t": b"\x01token", "u": USER + 1})
    with pytest.raises(extension.Refused):
        extension.take_snapshot(app_engine, sid2, _snapshot(cid))
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT canvas_token FROM student_secrets WHERE student_id = :s"),
                         {"s": sid2}).scalar() is not None


def test_a_retired_token_is_cancelled_at_canvas(owner_engine, app_engine):
    """Codex pass 8, P2: retiring the token clears StudyBuddy's copy and, after the listing commits, deletes it at Canvas
    (best effort, as account deletion does), so no working credential is left behind."""
    import base64
    import os
    from studybuddy_server import account, crypto
    from studybuddy_server.canvas_link import link_canvas
    keys = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())
    sid, cid = _student(owner_engine), _cid()
    link_canvas(app_engine, keys, sid, "yu", "1721~oldtokenvalue", prove=lambda o, t: str(USER))
    retired = []
    extension.take_snapshot(app_engine, sid, _snapshot(cid), on_retire=retired.append)
    assert len(retired) == 1 and extension.uses_extension(app_engine, sid)
    deleted = []

    class Ok:
        status_code = 200

    def fake_delete(url, headers, timeout):
        deleted.append((url, headers["Authorization"]))
        return Ok()
    assert account.revoke_retired(app_engine, keys, sid, retired[0], delete=fake_delete)
    assert deleted == [("https://yu.instructure.com/api/v1/users/self/tokens/1721", "Bearer 1721~oldtokenvalue")]
    extension.take_snapshot(app_engine, sid, _snapshot(cid), on_retire=retired.append)
    assert len(retired) == 1, "nothing to retire the second time"
