"""Hide a course (COAST-60, approved 2026-10-13): the student's own `enrolments.dropped`,
set by their agent through studybuddy_write or in Settings. A hidden class leaves the queue,
Today, the dashboard, get_courses and the night; its Canvas data stays, and showing it
again brings it all back."""
import json
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import ingest, mcp, outbox, tools
from studybuddy_server.db import student_scope
from tests.server.test_app import _csrf, _sign_in, client  # noqa: F401
from tests.server.test_choose_classes import _enrol, _item, _statuses
from tests.server.test_dashboard import _seed
from tests.server.test_ingest import FakeCanvas, _linked_student, keys  # noqa: F401
from tests.server.test_onboarding import _link, _sid
from tests.server.test_stage_notes import _student


def _write(app_engine, sid, what, **args):
    return tools.call(app_engine, sid, "studybuddy_write", {"what": what, "args": args})


def _dropped(app_engine, sid, course) -> bool:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT dropped FROM enrolments WHERE student_id = :s AND course_id = :c"),
                         {"s": sid, "c": course}).scalar_one()


def test_hide_and_show_through_the_door(owner_engine, app_engine):
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    assert [c["code"] for c in tools.call(app_engine, sid, "get_courses", {})] == ["ECO-1010"]
    reply = _write(app_engine, sid, "hide_course", course="eco-1010")
    assert reply == {"course": "ECO-1010", "hidden": True, "hidden_courses": ["ECO-1010"]}
    assert _dropped(app_engine, sid, course) is True
    assert tools.call(app_engine, sid, "get_courses", {}) == []
    assert tools.call(app_engine, sid, "studybuddy_read", {"what": "hidden_courses", "args": {}}) == ["ECO-1010"]
    assert _write(app_engine, sid, "show_course", course="eco1010") == {
        "course": "ECO-1010", "hidden": False, "hidden_courses": []}
    assert [c["code"] for c in tools.call(app_engine, sid, "get_courses", {})] == ["ECO-1010"]


def test_a_class_by_name_or_any_spelling_and_one_not_the_students_refused(owner_engine, app_engine):
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    with owner_engine.begin() as c:
        c.execute(text("UPDATE courses SET name = 'Intro to Economics' WHERE id = :c"), {"c": course})
    assert _write(app_engine, sid, "hide_course", course="economics")["hidden_courses"] == ["ECO-1010"]
    assert _write(app_engine, sid, "show_course", course="ECO 1010")["hidden_courses"] == []
    for other in ("ART-2000", "Talmud"):
        with pytest.raises(tools.ToolError, match="not one of|No class"):
            _write(app_engine, sid, "hide_course", course=other)


def test_hiding_takes_unstarted_work_and_its_syllabus_and_list_work_offers_none(owner_engine, app_engine):
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    queued, syllabus = _item(app_engine, sid, course, "queued"), _item(app_engine, sid, course, "queued", "syllabus")
    claimed, done = _item(app_engine, sid, course, "claimed"), _item(app_engine, sid, course, "done")
    _write(app_engine, sid, "hide_course", course="ECO-1010")
    with student_scope(app_engine, sid) as c:
        left = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())
    assert left == {claimed, done}, "unstarted work goes, the syllabus reading too; what is under way finishes"
    assert tools.list_work(app_engine, sid, tools.ListWork()) == [], "as for an unticked class: a claim under way finishes unlisted"


def test_a_stray_for_a_hidden_class_is_never_offered_started_or_counted(owner_engine, app_engine):
    """An insert racing the hide can land: list_work skips it, get_item will not claim it, and
    the next whoami drops it."""
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    _write(app_engine, sid, "hide_course", course="ECO-1010")
    stray, syllabus = _item(app_engine, sid, course, "queued"), _item(app_engine, sid, course, "queued", "syllabus")
    assert tools.list_work(app_engine, sid, tools.ListWork()) == []
    for item in (stray, syllabus):
        with pytest.raises(tools.ToolError):
            tools.get_item(app_engine, sid, tools.GetItem(id=item))
    tools.whoami(app_engine, sid)
    assert _statuses(app_engine, sid) == []


def test_the_night_email_does_not_count_a_hidden_classs_work(owner_engine):
    from tests.server.test_outbox import _student as _mailed
    sid, _ = _mailed(owner_engine)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                                "VALUES (:u, :c, 'ART-2000', 'x') RETURNING id"),
                           {"u": uni, "c": 600000 + uuid.uuid4().int % 99999}).scalar_one()
        c.execute(text("INSERT INTO enrolments (student_id, course_id, dropped) VALUES (:s, :c, true)"),
                  {"s": sid, "c": course})
        for kind, status in (("notes", "queued"), ("syllabus", "queued"), ("notes", "claimed")):
            c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                           "VALUES (:s, :k, :c, :h, 't', '{}', :st)"),
                      {"s": sid, "k": kind, "c": course, "h": uuid.uuid4().hex, "st": status})
        assert [r.waiting for r in outbox.due(c, sid)] == [0], "not even one claimed before the hide (Codex)"


def test_today_the_dashboard_and_review_leave_a_hidden_class_out(client, owner_engine, app_engine):
    """Codex pass 1: a written draft still due, the class's notes, quizzes and week summaries, and its
    flashcards all went on showing a hidden class."""
    from datetime import datetime, timedelta, timezone
    from studybuddy_server import dashboard, srs
    sid = _seed(owner_engine, app_engine, client)
    soon = (datetime.now(timezone.utc) + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    with student_scope(app_engine, sid) as c:      # the seeded draft's deadline, still ahead
        c.execute(text("UPDATE canvas_snapshots SET payload = jsonb_set(payload, '{due_at}', to_jsonb(CAST(:d AS text))) "
                       "WHERE student_id = :s AND endpoint = 'assignments'"), {"d": soon, "s": sid})
    today = datetime.now(timezone.utc).date()
    srs.build_cards(app_engine, sid, today)

    def shown() -> dict:
        view = dashboard.load(app_engine, sid, datetime.now(timezone.utc))
        return {"today": "Problem set 2" in json.dumps(tools.call(app_engine, sid, "get_today", {}), default=str),
                "grades": "PHY" in json.dumps(tools.call(app_engine, sid, "get_grades", {}), default=str),
                "chapters": bool(view.chapters), "weeks": bool(view.week_docs),
                "cards": (srs.due_count(app_engine, sid, today), len(srs.due(app_engine, sid, today)),
                          len(srs.decks(app_engine, sid, today)), len(srs.due_by_course(app_engine, sid, today)),
                          len(srs.due_days(app_engine, sid, today)), len(srs.due_lectures(app_engine, sid, today)))}
    before = shown()
    assert before["today"] and before["grades"] and before["chapters"] and before["weeks"]
    assert before["cards"] == (1, 1, 1, 1, 1, 1)
    _write(app_engine, sid, "hide_course", course="PHY-1021")
    assert shown() == {"today": False, "grades": False, "chapters": False, "weeks": False, "cards": (0, 0, 0, 0, 0, 0)}
    _write(app_engine, sid, "show_course", course="PHY-1021")
    assert shown() == before, "nothing was deleted: showing the class brings it all back"


def test_a_hidden_class_stays_active_through_ingest_so_showing_it_is_at_once(owner_engine, app_engine, keys):
    """Ingest skips a hidden class, so it must not read the skip as Canvas no longer listing it:
    `active` is Canvas's fact, `dropped` the student's."""
    sid = _linked_student(owner_engine, app_engine, keys)
    ingest.ingest(app_engine, sid, FakeCanvas())
    _write(app_engine, sid, "hide_course", course=_code_of(app_engine, sid, 102))
    assert ingest.ingest(app_engine, sid, FakeCanvas()).courses == 1, "a hidden class is not fetched"
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT e.active FROM enrolments e JOIN courses co ON co.id = e.course_id "
                              "WHERE co.canvas_course_id = 102")).scalar_one() is True
    _write(app_engine, sid, "show_course", course=_code_of(app_engine, sid, 102))
    assert len(tools.call(app_engine, sid, "get_courses", {})) == 2


def _code_of(app_engine, sid, canvas_id) -> str:
    from studybuddy.deadlines import bare_code
    with student_scope(app_engine, sid) as c:
        return bare_code(c.execute(text("SELECT code FROM courses WHERE canvas_course_id = :c"),
                                   {"c": canvas_id}).scalar_one()).upper()


def test_hiding_is_this_students_alone(owner_engine, app_engine, two_students):
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    other = two_students[1]
    with student_scope(app_engine, other) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": other, "c": course})
    _write(app_engine, sid, "hide_course", course="ECO-1010")
    assert _dropped(app_engine, other, course) is False
    assert [c["code"] for c in tools.call(app_engine, other, "get_courses", {})] == ["ECO-1010"]


def test_the_doors_are_listed_and_the_agent_is_told(owner_engine, app_engine):
    assert {"hide_course", "show_course"} <= set(tools.DOOR_WRITES)
    assert "hidden_courses" in tools.DOOR_READS
    assert "hide_course" in mcp.INSTRUCTIONS


def test_settings_hides_and_shows_a_class(client, app_engine, owner_engine):
    from tests.server.test_app import _pass_setup
    _sign_in(client)
    _link(client, answer=False)
    _pass_setup(client, app_engine)
    sid = _sid(client, app_engine)
    keep, hide = _enrol(owner_engine, app_engine, sid, "BIO-1011"), _enrol(owner_engine, app_engine, sid, "ART-2000")
    page = client.get("/?tab=settings").text
    assert "action='/settings/hidden'" in page and f"name=hide value={hide}>" in page
    queued = _item(app_engine, sid, hide, "queued")
    assert client.post("/settings/hidden", data={"hide": [str(hide)], "csrf": _csrf(client)}).status_code == 303
    assert _dropped(app_engine, sid, hide) is True and _dropped(app_engine, sid, keep) is False
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE id = :i"), {"i": queued}).scalar() == 0
    page = client.get("/?tab=settings").text
    assert f"name=hide value={hide} checked" in page, "a hidden class is still listed, to show again"
    assert f"name=finn value={hide}" not in page, "and is not offered to make notes for"
    client.post("/settings/hidden", data={"csrf": _csrf(client)})
    assert _dropped(app_engine, sid, hide) is False


def test_a_settings_post_reaches_only_the_students_own_classes(client, app_engine, owner_engine, two_students):
    from tests.server.test_app import _pass_setup
    _sign_in(client)
    _link(client, answer=False)
    _pass_setup(client, app_engine)
    other = two_students[1]
    theirs = _enrol(owner_engine, app_engine, other, "CHE-1000")
    client.post("/settings/hidden", data={"hide": [str(theirs), str(uuid.uuid4())], "csrf": _csrf(client)})
    assert _dropped(app_engine, other, theirs) is False


def test_a_hidden_classs_lectures_and_choices_are_out_of_sight_and_its_cards_hold_no_slot(owner_engine, app_engine):
    """Codex pass 2: the Upload tab still listed a hidden class's lectures, the lecture's class
    choices still offered it, and its unreviewed cards took the day's new-card slots."""
    from datetime import date, datetime, timezone
    from studybuddy_server import helper, srs, upload
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    other = _enrol(owner_engine, app_engine, sid, "BIO-1011")
    day = date(2026, 10, 13)
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO recordings (student_id, course_id, filename, posted_on, content_hash, text) "
                       "VALUES (:s, :c, 'eco.txt', :d, 'h-eco', 'words')"), {"s": sid, "c": course, "d": day})
        for code, cid, n in (("ECO-1010", course, srs.NEW_PER_DAY), ("BIO-1011", other, 1)):
            item = _item(app_engine, sid, cid, "done")
            c.execute(text("UPDATE work_items SET title = :t WHERE id = :i"), {"t": f"{code}: Chapter 1", "i": item})
            for k in range(n):
                c.execute(text("INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
                               "VALUES (:s, :i, :q, :q, 'a', :d)"), {"s": sid, "i": item, "q": f"{code} q{k}", "d": day})
    _write(app_engine, sid, "hide_course", course="ECO-1010")
    with student_scope(app_engine, sid) as c:
        assert [r["filename"] for r in upload.listing(c, sid)] == []
        srs.spread_new(c, sid, day)
    assert all("ECO" not in k for k in helper.choices(app_engine, sid, datetime.now(timezone.utc)))
    assert [q["question"] for q in srs.due(app_engine, sid, day)] == ["BIO-1011 q0"], "not pushed back by hidden cards"
    _write(app_engine, sid, "show_course", course="ECO-1010")
    with student_scope(app_engine, sid) as c:
        assert [r["filename"] for r in upload.listing(c, sid)] == ["eco.txt"]
