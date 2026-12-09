"""The student's own agent reads the syllabus (decision 2026-10-02, the
student's agent reads the syllabus; plan step 4, slice S3). A `syllabus`
item carries the text and the rules; the agent answers through studybuddy_write;
StudyBuddy checks the answer without a model, keeps it as that student's reading
alone, and can put the last one back."""
import json
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import calls, extraction, mcp, staging, tools
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_dashboard import EXTRACT, _seed, client  # noqa: F401

SYL = ("Physics I (PHY 1021). Grading: Final 70 percent, Homework 30 percent of the grade. "
       "No AI on graded work. Class meets Monday and Wednesday, 10:00 to 11:15, in Furst 401.")
READ = {**EXTRACT, "key_dates": [],
        "components": [{"name": "Final", "weight_pct": 70}, {"name": "Homework", "weight_pct": 30}]}


def _course(app_engine, sid) -> uuid.UUID:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar_one()


def _item(app_engine, sid, body=SYL) -> str:
    assert staging.stage_syllabus(app_engine, sid, {_course(app_engine, sid): body}) == 1
    (work,) = tools.call(app_engine, sid, "list_work", {})
    assert work["kind"] == "syllabus" and work["course"] == "PHY-1021-261"
    return work["id"]


def _write(app_engine, sid, what, **args):
    return tools.call(app_engine, sid, "studybuddy_write", {"what": what, "args": args})


def _grading(app_engine, sid) -> list[str]:
    (course,) = tools.call(app_engine, sid, "get_courses", {})
    return [c["name"] for c in course["grading"]]


def test_a_syllabus_is_staged_once_with_its_text_the_rules_and_the_shape(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    brief = tools.call(app_engine, sid, "get_item", {"id": item})["brief"]
    assert brief["text"] == SYL and brief["rules"] == extraction.PROMPT and "ai_policy" not in json.dumps(brief["shape"])
    assert "syllabus_extract" in brief["then"] and brief["course"] == "PHY-1021-261"
    assert staging.stage_syllabus(app_engine, sid, {_course(app_engine, sid): SYL}) == 0, "the same text is one item"
    _write(app_engine, sid, "syllabus_extract", id=item, extract=READ)
    assert staging.stage_syllabus(app_engine, sid, {_course(app_engine, sid): SYL}) == 0, "read already"
    assert staging.stage_syllabus(app_engine, sid, {_course(app_engine, sid): SYL + " Late work loses a grade."}) == 1


def test_the_agents_reading_is_that_students_alone(client, app_engine, owner_engine, two_students):
    sid = _seed(owner_engine, app_engine, client)
    course, other = _course(app_engine, sid), two_students[1]
    with student_scope(app_engine, other) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": other, "c": course})
    item = _item(app_engine, sid)
    got = _write(app_engine, sid, "syllabus_extract", id=item, extract=READ)
    assert got["read"] is True and got["course"] == "PHY-1021" and got["flags"] == []
    assert _grading(app_engine, sid) == ["Final", "Homework"], "the student's own reading applies to them"
    assert _grading(app_engine, other) == ["Final"], "and to nobody else in the section"
    with student_scope(app_engine, sid) as c:      # a student's reading is their own row, in a private table
        row = c.execute(text("SELECT r.student_id, r.extracted_by FROM student_readings r JOIN enrolments e "
                             "ON e.extract_id = r.id WHERE e.student_id = :s"), {"s": sid}).one()
    with student_scope(app_engine, other) as c:
        assert c.execute(text("SELECT count(*) FROM student_readings")).scalar_one() == 0, "nobody else can see it"
    with shared_scope(app_engine) as c:
        assert c.execute(text("SELECT count(*) FROM course_extracts WHERE course_id = :c"), {"c": course}).scalar_one() == 1, \
            "the pooled table took nothing"
        pooled = c.execute(text("SELECT x.payload FROM courses co JOIN course_extracts x ON x.id = co.current_extract_id "
                                "WHERE co.id = :c"), {"c": course}).scalar_one()
    assert (row.student_id, row.extracted_by) == (sid, "agent") and len(pooled["components"]) == 1
    assert tools.call(app_engine, sid, "list_work", {}) == [], "the item is done"


def test_a_teachers_address_survives_the_agents_reading(client, app_engine, owner_engine):
    """A teacher's address is matched against the syllabus text, which a reading reaches through its
    material row: a reading with none would blank every address."""
    sid = _seed(owner_engine, app_engine, client)
    course = _course(app_engine, sid)
    with shared_scope(app_engine) as c:
        material = c.execute(text(
            "INSERT INTO course_materials (course_id, filename, kind, content_hash, text) "
            "VALUES (:c, 'syllabus.pdf', 'syllabus', :h, :t) RETURNING id"),
            {"c": course, "h": extraction.text_hash(SYL), "t": SYL}).scalar_one()
    _write(app_engine, sid, "syllabus_extract", id=_item(app_engine, sid), extract=READ)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT material_id FROM student_readings")).scalar_one() == material


def test_a_bad_reading_is_refused_and_nothing_is_stored(client, app_engine, owner_engine, two_students):
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    with pytest.raises(tools.ToolError, match="invalid arguments: extract"):
        _write(app_engine, sid, "syllabus_extract", id=item, extract={**READ, "components": "seventy"})
    with pytest.raises(tools.ToolError, match="no such syllabus item"):
        _write(app_engine, two_students[1], "syllabus_extract", id=item, extract=READ)
    with pytest.raises(tools.ToolError, match="no such syllabus item"):
        _write(app_engine, sid, "syllabus_extract", id=str(uuid.uuid4()), extract=READ)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT extract_id FROM enrolments WHERE student_id = :s"), {"s": sid}).scalar() is None
    assert [w["id"] for w in tools.call(app_engine, sid, "list_work", {})] == [item], "still to be read"
    # What code can see but cannot be sure of is kept as a flag, not refused.
    odd = _write(app_engine, sid, "syllabus_extract", id=item,
                 extract={**READ, "components": [{"name": "Final", "weight_pct": 45}]})
    assert odd["read"] is True and any("45" in f for f in odd["flags"])


def test_a_syllabus_brief_staged_before_the_policy_went_gets_todays_rules(client, app_engine, owner_engine):
    """A syllabus item staged before 2026-10-13 stored rules and a shape asking for the AI policy; a
    re-run stages nothing new for the same text, so get_item hands out today's rules and shape."""
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    old = {"rules": "ai_policy_mode: FULL, ASSIST, CHECK or UNKNOWN; ai_policy_quote is the sentence.",
           "shape": {"properties": {"ai_policy_mode": {}, "ai_policy_quote": {}}}}
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET brief = brief || CAST(:b AS jsonb) WHERE id = :i"),
                  {"b": json.dumps(old), "i": item})
    brief = tools.call(app_engine, sid, "get_item", {"id": item})["brief"]
    assert brief["rules"] == extraction.PROMPT and "ai_policy" not in json.dumps(brief)
    assert brief["text"] == SYL


def test_a_reading_can_be_put_back(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    _write(app_engine, sid, "syllabus_extract", id=item, extract=READ)
    _write(app_engine, sid, "syllabus_extract", id=item,
           extract={**READ, "components": READ["components"] + [{"name": "Labs", "weight_pct": 0}]})
    assert _grading(app_engine, sid) == ["Final", "Homework", "Labs"], "a corrected reading replaces the last"
    assert _write(app_engine, sid, "syllabus_undo", course="phy-1021")["reading"] == "yours, the one before"
    assert _grading(app_engine, sid) == ["Final", "Homework"]
    assert _write(app_engine, sid, "syllabus_undo", course="PHY-1021")["reading"] == "the one StudyBuddy read for the class"
    assert _grading(app_engine, sid) == ["Final"]
    with pytest.raises(tools.ToolError, match="nothing to put back"):
        _write(app_engine, sid, "syllabus_undo", course="PHY-1021")
    with pytest.raises(tools.ToolError, match="not one of this student's classes"):
        _write(app_engine, sid, "syllabus_undo", course="ECO-1010")
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM student_readings")).scalar_one() == 2, "nothing is deleted"


def test_settings_says_whose_reading_is_in_use(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert "read it for you" not in client.get("/").text
    _write(app_engine, sid, "syllabus_extract", id=_item(app_engine, sid), extract=READ)
    page = client.get("/").text
    assert "Finn read it for you on " in page and "put the last reading back" in page


def test_the_doors_the_instructions_the_log_and_the_schema(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert {"syllabus_extract", "syllabus_undo"} <= set(tools.DOOR_WRITES) and "syllabus_extract" not in tools.REGISTRY
    can = {c["what"]: c for c in tools.call(app_engine, sid, "whoami", {})["can"]}
    assert can["syllabus_extract"]["door"] == "studybuddy_write"
    assert set(can["syllabus_extract"]["args"]) == {"id", "course", "text", "extract"}   # course and text: a syllabus in a chat
    assert "syllabus_extract" in mcp.INSTRUCTIONS and "a syllabus item" in mcp.INSTRUCTIONS
    # An agent that read a syllabus did work: it is not one that connected and wrote nothing.
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'queued', created_at = now() - interval '6 hours' "
                       "WHERE student_id = :s AND kind = 'notes'"), {"s": sid})
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) VALUES (:s, now() - interval '5 hours', 'list_work', true), "
                       "(:s, now() - interval '5 hours', 'syllabus_extract', true)"), {"s": sid})
        assert calls.today(c, sid)["idle_at"] is None
    # Deleting an account takes its readings with it, and frees the enrolment first.
    with owner_engine.connect() as c:
        rules = dict(c.execute(text(
            "SELECT conname, confdeltype FROM pg_constraint WHERE conname IN "
            "('enrolments_extract_id_fkey', 'student_readings_student_id_fkey')")).all())
        kinds = c.execute(text("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'work_items_kind_check'")).scalar()
    assert rules == {"enrolments_extract_id_fkey": "n", "student_readings_student_id_fkey": "c"} and "'syllabus'" in kinds


def test_the_night_stages_the_syllabus_it_found(owner_engine, app_engine, monkeypatch):
    from studybuddy_server import nightly
    from tests.server.test_ingest import FakeCanvas
    from tests.server.test_nightly import _api, _keys, _linked
    from studybuddy_server import agentpath
    sid = _linked(owner_engine, app_engine, _keys())
    api = _api(monkeypatch)
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text", lambda canvas, cid: (SYL, {"id": 9, "display_name": "s.pdf"}))
    api.expected_text = SYL
    # Off the agent path, the night reads as it always has, and stages no syllabus (decision 2026-10-02).
    assert nightly.run_night(app_engine, sid, FakeCanvas(), api).status == "ok"
    assert [w for w in tools.call(app_engine, sid, "list_work", {}) if w["kind"] == "syllabus"] == []
    # On it, the syllabus is found and staged for the agent, first, and StudyBuddy's own model is not asked.
    agentpath.switch(app_engine, sid, True)
    calls = api.calls
    assert nightly.run_night(app_engine, sid, FakeCanvas(), api).status == "ok"
    staged = [w for w in tools.call(app_engine, sid, "list_work", {}) if w["kind"] == "syllabus"]
    assert len(staged) == 2 and api.calls == calls
    assert tools.call(app_engine, sid, "get_item", {"id": staged[0]["id"]})["brief"]["text"] == SYL


# syllabus_extract (the item, the insert, the enrolment, the item done, and since 2026-10-10 two for what is
# left, so ChatGPT goes on to the next item), syllabus_undo (the class, the present reading, the one before, the enrolment)
READING_QUERIES = (9, 8)


def test_a_reading_and_putting_one_back_cost_a_fixed_number_of_queries(client, app_engine, owner_engine):
    from sqlalchemy import event
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)

    def counted(fn) -> int:
        queries: list[str] = []
        count = lambda *a: queries.append(a[2])     # noqa: E731
        event.listen(app_engine, "before_cursor_execute", count)
        try:
            fn()
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return len(queries)
    ran = (counted(lambda: _write(app_engine, sid, "syllabus_extract", id=item, extract=READ)),
           counted(lambda: _write(app_engine, sid, "syllabus_undo", course="PHY-1021")))
    assert ran == READING_QUERIES, f"lower READING_QUERIES to {ran}"


def test_putting_back_never_lands_on_a_reading_the_student_already_left(client, app_engine, owner_engine):
    """Review, 2026-10-02: A, B, undo, C, undo must end on A. "The newest row older than the present
    one" is B, the very reading the student undid."""
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    with_ = lambda *names: {**READ, "components": [{"name": n, "weight_pct": 0} for n in names]}   # noqa: E731
    _write(app_engine, sid, "syllabus_extract", id=item, extract=with_("A"))
    _write(app_engine, sid, "syllabus_extract", id=item, extract=with_("B"))
    _write(app_engine, sid, "syllabus_undo", course="PHY-1021")
    assert _grading(app_engine, sid) == ["A"]
    _write(app_engine, sid, "syllabus_extract", id=item, extract=with_("C"))
    assert _grading(app_engine, sid) == ["C"]
    _write(app_engine, sid, "syllabus_undo", course="PHY-1021")
    assert _grading(app_engine, sid) == ["A"], "not B, which was undone"
    _write(app_engine, sid, "syllabus_undo", course="PHY-1021")
    assert _grading(app_engine, sid) == ["Final"], "before A there was the section's"


def test_an_item_is_read_against_coasts_own_text(client, app_engine, owner_engine):
    """An item's reading is of StudyBuddy's own text, never one the agent brings with it."""
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    with pytest.raises(tools.ToolError):
        tools.call(app_engine, sid, "studybuddy_write", {"what": "syllabus_extract", "args": {
            "id": item, "extract": READ, "text": "Grading: Final 100 percent."}})


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")


def test_a_syllabus_answer_says_what_is_left(client, app_engine, owner_engine):
    """Ari, 2026-10-10: ChatGPT answered three syllabi and stopped with notes waiting. A submit says what is
    left and to go on; a syllabus answer said nothing, so it says the same now."""
    from tests.server.test_connector import _stage
    sid = _seed(owner_engine, app_engine, client)
    item = _item(app_engine, sid)
    _stage(app_engine, sid, kind="notes", title="PHY: ch 9")
    got = _write(app_engine, sid, "syllabus_extract", id=item, extract=READ)
    assert got["read"] is True and got["queue"]["left"] >= 1 and "get_item" in got["queue"]["then"]
