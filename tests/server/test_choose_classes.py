"""The classes Finn works on (plan 2026-10-08): every class on until the student
unticks it on Meet Finn or in Settings; an unticked class gets no notes, drafts or
mock exams, its unstarted items go, and Today still shows it."""
import uuid

from sqlalchemy import text

from studybuddy_server import agentpath, staging, tools
from studybuddy_server.db import student_scope
from tests.server.test_app import _csrf, _sign_in, client  # noqa: F401
from tests.server.test_onboarding import _link, _sid
from tests.server.test_stage_notes import FakeClient, _student, fake_extract  # noqa: F401


def _finn_on(app_engine, sid, course, on: bool) -> None:
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE enrolments SET finn_on = :v WHERE student_id = :s AND course_id = :c"),
                  {"v": on, "s": sid, "c": course})


def _item(app_engine, sid, course, status: str, kind: str = "notes") -> uuid.UUID:
    with student_scope(app_engine, sid) as c:
        return c.execute(text(
            "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
            "VALUES (:s, :k, :c, :h, :t, '{}', :st) RETURNING id"),
            {"s": sid, "k": kind, "c": course, "h": uuid.uuid4().hex, "t": f"{kind} {status}", "st": status}).scalar_one()


def _statuses(app_engine, sid) -> list[str]:
    with student_scope(app_engine, sid) as c:
        return sorted(c.execute(text("SELECT status FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())


def test_every_class_is_on_until_unticked(owner_engine, app_engine):
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT finn_on FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar() is True


def test_an_unticked_class_stages_no_notes(owner_engine, app_engine, fake_extract):
    sid, course, _ = _student(owner_engine, app_engine)
    _finn_on(app_engine, sid, course, False)
    assert staging.stage_notes(app_engine, sid, FakeClient()) == (0, [])
    assert _statuses(app_engine, sid) == []
    _finn_on(app_engine, sid, course, True)          # ticked again: the next run stages it
    assert staging.stage_notes(app_engine, sid, FakeClient())[0] == 3


def test_list_work_offers_nothing_for_an_unticked_class_but_its_syllabus(owner_engine, app_engine):
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    _item(app_engine, sid, course, "queued")
    _item(app_engine, sid, course, "queued", kind="syllabus")
    _finn_on(app_engine, sid, course, False)
    assert [w["kind"] for w in tools.list_work(app_engine, sid, tools.ListWork())] == ["syllabus"]


def _course_of(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s ORDER BY course_id"),
                         {"s": sid}).scalars().all()


def _enrol(owner_engine, app_engine, sid, code: str) -> uuid.UUID:
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        course = c.execute(text(
            "INSERT INTO courses (university_id, canvas_course_id, code, name) VALUES (:u, :c, :k, :n) RETURNING id"),
            # A bigint band of its own, wide enough that two draws in one run do not collide (a 1-in-100k
            # band did, train 37: duplicate canvas_course_id).
            {"u": uni, "c": 3 * 10**12 + uuid.uuid4().int % 10**12, "k": code, "n": f"{code} class"}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": course})
    return course


def test_meet_finn_lists_the_classes_ticked_and_saves_the_unticked(client, app_engine, owner_engine):
    _sign_in(client)
    _link(client, answer=False)
    sid = _sid(client, app_engine)
    # Off the agent path, where Meet Finn still asks it (decision 2026-11-22: the chat asks on the path).
    agentpath.switch(app_engine, sid, False)
    keep, drop = _enrol(owner_engine, app_engine, sid, "BIO-1011"), _enrol(owner_engine, app_engine, sid, "ART-2000")
    # Meet Finn is out of the wizard (2026-11-26) and out of Replay setup (Codex pass 6); Settings keeps the list
    # (test_settings_turns_a_class_off_and_on). The questions route still takes it, below.
    queued, claimed, done = (_item(app_engine, sid, drop, s) for s in ("queued", "claimed", "done"))
    _item(app_engine, sid, drop, "queued", kind="syllabus")
    _item(app_engine, sid, keep, "queued")
    r = client.post("/onboarding/questions", data={"classes": "1", "finn": [str(keep)], "csrf": _csrf(client)})
    assert r.status_code == 303
    with student_scope(app_engine, sid) as c:
        on = dict(c.execute(text("SELECT course_id, finn_on FROM enrolments WHERE student_id = :s"), {"s": sid}).all())
        left = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s AND course_id = :c"),
                             {"s": sid, "c": drop}).scalars())
    assert on[keep] is True and on[drop] is False
    assert queued not in left and {claimed, done} <= left, "only unstarted work goes"
    assert len(left) == 3, "the class's syllabus item stays"


def test_skip_and_a_form_without_the_list_change_no_class(client, app_engine, owner_engine):
    _sign_in(client)
    _link(client, answer=False)
    sid = _sid(client, app_engine)
    course = _enrol(owner_engine, app_engine, sid, "BIO-1011")
    client.post("/onboarding/questions", data={"skip": "1", "classes": "1", "csrf": _csrf(client)})
    client.post("/onboarding/questions", data={"csrf": _csrf(client)})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT finn_on FROM enrolments WHERE course_id = :c"), {"c": course}).scalar() is True


def test_settings_turns_a_class_off_and_on(client, app_engine, owner_engine):
    from tests.server.test_app import _pass_setup
    _sign_in(client)
    _link(client, answer=False)
    _pass_setup(client, app_engine)
    sid = _sid(client, app_engine)
    course = _enrol(owner_engine, app_engine, sid, "BIO-1011")
    page = client.get("/?tab=settings").text
    assert "action='/settings/classes'" in page and f"name=finn value={course} checked" in page
    queued = _item(app_engine, sid, course, "queued")
    assert client.post("/settings/classes", data={"csrf": _csrf(client)}).status_code == 303
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT finn_on FROM enrolments WHERE course_id = :c"), {"c": course}).scalar() is False
        assert c.execute(text("SELECT count(*) FROM work_items WHERE id = :i"), {"i": queued}).scalar() == 0
    client.post("/settings/classes", data={"finn": [str(course)], "csrf": _csrf(client)})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT finn_on FROM enrolments WHERE course_id = :c"), {"c": course}).scalar() is True


def test_a_class_unticked_while_the_night_reads_its_files_gets_no_item(owner_engine, app_engine, monkeypatch):
    """Codex P2 (2026-10-09): the class was read as on, then unticked while its files were fetched;
    the insert re-reads it, so nothing is stored for it."""
    sid, course, _ = _student(owner_engine, app_engine)

    def untick_then_read(name, data):
        with student_scope(app_engine, sid) as c:
            staging.choose_classes(c, sid, [])
        return f"text of {name}"
    monkeypatch.setattr(staging, "extract_text", untick_then_read)
    assert staging.stage_notes(app_engine, sid, FakeClient())[0] == 0
    assert _statuses(app_engine, sid) == []


def test_an_item_that_lands_beside_an_untick_goes_at_the_next_run(owner_engine, app_engine):
    """Codex pass 2 (2026-10-09): no lock, so an insert racing the untick can land; the next whoami's
    staging drops it, and a claimed or done item stays."""
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    _finn_on(app_engine, sid, course, False)
    stray, claimed = _item(app_engine, sid, course, "queued"), _item(app_engine, sid, course, "claimed")
    with student_scope(app_engine, sid) as c:
        staging.drop_unticked(c, sid)
        left = set(c.execute(text("SELECT id FROM work_items WHERE student_id = :s"), {"s": sid}).scalars())
    assert stray not in left and claimed in left


def test_a_stray_is_never_started_and_whoami_drops_it_whatever_the_account(owner_engine, app_engine):
    """Codex pass 3 (2026-10-09): get_item will not claim an unticked class's queued item, and whoami
    drops it before counting even for an account the paywall keeps from staging."""
    import pytest
    sid, course, _ = _student(owner_engine, app_engine, with_files=False)
    _finn_on(app_engine, sid, course, False)
    stray = _item(app_engine, sid, course, "queued")
    with pytest.raises(tools.ToolError):
        tools.get_item(app_engine, sid, tools.GetItem(id=stray))
    with owner_engine.begin() as c:
        c.execute(text("UPDATE students SET state = 'expired' WHERE id = :s"), {"s": sid})
    token = tools.PAYWALL.set("on")
    try:
        assert tools.whoami(app_engine, sid)["staged"] == {}
    finally:
        tools.PAYWALL.reset(token)
    assert _statuses(app_engine, sid) == []


def test_an_unticked_class_leaves_the_classes_list_and_keeps_its_deadlines(client, app_engine, owner_engine):
    """Ari, 2026-10-14: a class unticked under Make notes for has nothing to read, so it is not in the
    sidebar's Classes, the phone's Classes panel or a reader page's rail; its deadlines stay (plan 2026-10-08)."""
    import re
    from datetime import datetime, timezone
    from studybuddy_server import dashboard
    from tests.server.test_app import _pass_setup
    _sign_in(client)
    _link(client, answer=False)
    _pass_setup(client, app_engine)
    sid = _sid(client, app_engine)
    keep, drop = _enrol(owner_engine, app_engine, sid, "BIO-1011"), _enrol(owner_engine, app_engine, sid, "ART-2000")
    client.post("/settings/classes", data={"finn": [str(keep)], "csrf": _csrf(client)})

    def listed(page: str) -> str:
        return "".join(re.findall(r"class=rclpanel>.*?</div></div>|class=clpanel>.*?</div>", page, re.S))
    shown = listed(client.get("/").text)
    assert "BIO-1011" in shown and "ART-2000" not in shown
    assert [c["code"] for c in dashboard.frame(app_engine, sid)[0]] == ["BIO-1011"]
    assert {c["code"] for c in dashboard.load(app_engine, sid, datetime.now(timezone.utc)).courses} == \
        {"BIO-1011", "ART-2000"}, "the class is still read for its deadlines"
    client.post("/settings/classes", data={"finn": [str(keep), str(drop)], "csrf": _csrf(client)})
    assert "ART-2000" in listed(client.get("/").text), "ticked again, it is back"
    client.post("/settings/classes", data={"csrf": _csrf(client)})
    page = client.get("/").text
    assert "id=clfold" not in page and "clsbtn" not in page and "id=clmenu" not in page, \
        "every class unticked: no empty Classes menu (Codex P3)"


def test_an_unticked_class_with_notes_the_student_filed_stays_in_the_classes_list(client, app_engine, owner_engine):
    """COAST-100: notes a student hands their agent for an unticked class are still filed (plan 2026-10-08), so
    that class has something to read and stays in the Classes list and a reader page's rail, or its notes
    have no class to be read under."""
    import re
    from studybuddy_server import dashboard
    from tests.server.test_app import _pass_setup
    from tests.server.test_shell_tools import GOOD
    _sign_in(client)
    _link(client, answer=False)
    _pass_setup(client, app_engine)
    sid = _sid(client, app_engine)
    keep, _ = _enrol(owner_engine, app_engine, sid, "BIO-1011"), _enrol(owner_engine, app_engine, sid, "ART-2000")
    client.post("/settings/classes", data={"finn": [str(keep)], "csrf": _csrf(client)})
    tools.call(app_engine, sid, "submit_handed_notes", {**GOOD, "course": "ART-2000", "chapter": "Reading: Gombrich"})

    def listed(page: str) -> str:
        return "".join(re.findall(r"class=rclpanel>.*?</div></div>|class=clpanel>.*?</div>", page, re.S))
    shown = listed(client.get("/").text)
    assert "BIO-1011" in shown and "ART-2000" in shown
    assert [c["code"] for c in dashboard.frame(app_engine, sid)[0]] == ["ART-2000", "BIO-1011"]
