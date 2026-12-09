"""A lecture the student saved to their Drive (plan 2026-10-07): Finn reads it
with the student's own Drive connector and files notes through the door
`lecture_notes`, naming the Drive file. StudyBuddy keeps the file's id, never its
text, so `lectures_filed` can tell the next run which files are done."""
import pytest
from sqlalchemy import text

from studybuddy_server import mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401
from tests.server.test_shell_tools import GOOD

FILE = "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"


def _write(app_engine, sid, **over):
    return tools.call(app_engine, sid, "studybuddy_write",
                      {"what": "lecture_notes", "args": {**GOOD, "drive_file": FILE, **over}})


def _filed(app_engine, sid):
    return tools.call(app_engine, sid, "studybuddy_read", {"what": "lectures_filed"})["filed"]


def test_a_lecture_from_drive_is_filed_once_by_its_file_and_its_text_is_not_kept(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    assert _filed(app_engine, sid) == []
    got = _write(app_engine, sid)
    assert got["version"] == 1
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE meta ? 'drive_file'")).scalar_one()
        assert c.execute(text("SELECT count(*) FROM recordings")).scalar_one() == 0
    assert meta["drive_file"] == FILE and meta["from_lecture"] is True
    assert _filed(app_engine, sid) == [FILE]
    # The same file again is refused before anything is written: a run that missed the read files nothing twice.
    again = _write(app_engine, sid, chapter="Something else")
    assert again == {"already_filed": FILE}
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions WHERE meta ? 'from_lecture'")).scalar_one() == 1


def test_another_students_file_is_not_theirs(client, app_engine, owner_engine, two_students):
    sid = _seed(owner_engine, app_engine, client)
    _write(app_engine, sid)
    assert _filed(app_engine, two_students[1]) == []


def test_a_lecture_keeps_handed_notes_own_rules_and_a_drive_id_shape(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(tools.ToolError, match="invalid arguments: drive_file"):
        _write(app_engine, sid, drive_file="../x")
    with pytest.raises(tools.ToolError, match="invalid arguments: quiz"):
        _write(app_engine, sid, quiz=GOOD["quiz"][:2])
    with pytest.raises(tools.ToolError, match="not one of this student's classes"):
        _write(app_engine, sid, course="ECO-1010")
    assert _filed(app_engine, sid) == []


def test_the_free_week_gates_a_lecture_as_it_gates_handed_notes(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(tools.ToolError, match="has not started"):
        tools.call(app_engine, sid, "studybuddy_write", {"what": "lecture_notes", "args": {**GOOD, "drive_file": FILE}},
                   paywall="https://studybuddy.test")


def test_the_agent_is_told_the_lecture_step(client, app_engine):
    told = mcp.INSTRUCTIONS
    assert "The lecture step" in told and "Voice recordings" in told
    assert "lectures_filed" in told and "lecture_notes" in told
    assert "empty" in told, "a file Drive has not read yet waits for the next run"


def _place(app_engine, sid, saved_at):
    return tools.call(app_engine, sid, "studybuddy_read", {"what": "lecture_class", "args": {"saved_at": saved_at}})


def test_studybuddy_places_a_lecture_by_when_it_was_saved_on_any_past_day(client, app_engine, owner_engine):
    # Codex P1: get_calendar starts today, so the agent could not place yesterday's lecture. StudyBuddy does it.
    sid = _seed(owner_engine, app_engine, client)              # PHY-1021 MO/WE 10:00-11:15 from 26 Aug
    assert _place(app_engine, sid, "2026-09-16T18:39:00-04:00") == {"course": "PHY-1021",
                                                                      "choices": ["PHY-1021 · Physics I"]}
    # Before that day's class ended, or a day with none: StudyBuddy does not guess, and offers every class.
    for when in ("2026-09-16T09:00:00-04:00", "2026-09-17T18:00:00-04:00"):
        got = _place(app_engine, sid, when)
        assert got["course"] is None and got["choices"] == ["PHY-1021 · Physics I"]


def test_two_lectures_on_one_subject_are_two_notes(client, app_engine, owner_engine):
    # Codex P2: keyed on the chapter, the second lecture became version 2 of the first and hid it.
    sid = _seed(owner_engine, app_engine, client)
    _write(app_engine, sid)
    other = "1ZyXwVuTsRqPoNmLkJiHgFeDcBa543210"
    assert _write(app_engine, sid, drive_file=other)["version"] == 1
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE brief ? 'drive_file'")).scalar_one() == 2
    assert set(_filed(app_engine, sid)) == {FILE, other}


def test_a_file_is_one_item_by_the_tables_own_key_so_a_race_cannot_file_it_twice(client, app_engine, owner_engine,
                                                                                  monkeypatch):
    # Codex P2: the check and the insert were two transactions. The file is now the item's source key,
    # so the unique (student, kind, source_hash) index decides, whatever ran the check before it.
    sid = _seed(owner_engine, app_engine, client)
    from studybuddy_server.tools import _hash
    _write(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        key = c.execute(text("SELECT source_hash FROM work_items WHERE brief->>'drive_file' = :f"), {"f": FILE}).scalar_one()
    assert key == _hash("drive\x00" + FILE)
    monkeypatch.setattr(tools, "_drive_filed", lambda engine, sid: [])   # a run that looked before the first filed
    assert _write(app_engine, sid, chapter="Another name") == {"already_filed": FILE}


def test_the_lecture_step_has_no_window_that_drops_a_file(client, app_engine):
    # Codex P2: a 14-day listing dropped a file that read empty near the edge, and a backlog after a gap.
    told = mcp.INSTRUCTIONS
    step = told[told.index("The lecture step"):told.index("Finish with report_run")]
    assert "14 days" not in step and "every PDF or Google Doc" in step and "lecture_class" in step


def test_the_saved_time_is_read_on_the_students_own_campus_clock(client, app_engine, owner_engine):
    # Codex pass 2: Eastern for everyone placed a Los Angeles student's 09:00 save after their 10:00 class.
    sid = _seed(owner_engine, app_engine, client)
    uni = "(SELECT university_id FROM students WHERE id = :s)"
    with owner_engine.begin() as c:                     # the seeded university is shared: put its zone back after
        was = c.execute(text(f"SELECT timezone FROM universities WHERE id = {uni}"), {"s": sid}).scalar_one()
        c.execute(text(f"UPDATE universities SET timezone = 'America/Los_Angeles' WHERE id = {uni}"), {"s": sid})
    try:
        assert _place(app_engine, sid, "2026-09-16T09:00:00-07:00")["course"] is None
        assert _place(app_engine, sid, "2026-09-16T12:00:00-07:00")["course"] == "PHY-1021"
    finally:
        with owner_engine.begin() as c:
            c.execute(text(f"UPDATE universities SET timezone = :z WHERE id = {uni}"), {"s": sid, "z": was})


def test_a_class_still_running_when_the_file_was_saved_is_not_passed_over(client, app_engine, owner_engine,
                                                                          monkeypatch):
    # Codex pass 2: Physics ended 11:15, Maths runs 11:30-12:45; a Maths lecture saved at 12:00 went to Physics.
    from datetime import datetime as dt
    from types import SimpleNamespace as Session

    from studybuddy_server import helper
    sid = _seed(owner_engine, app_engine, client)
    day = [Session(summary="PHY-1021 — Physics I", start=dt(2026, 9, 16, 10), end=dt(2026, 9, 16, 11, 15)),
           Session(summary="MAT-1411 — Calculus", start=dt(2026, 9, 16, 11, 30), end=dt(2026, 9, 16, 12, 45))]
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: day)
    got = _place(app_engine, sid, "2026-09-16T12:00:00-04:00")
    assert got["course"] is None and got["choices"]
    assert _place(app_engine, sid, "2026-09-16T13:00:00-04:00")["course"] == "MAT-1411"


def test_a_file_whose_note_never_landed_is_not_counted_as_filed(client, app_engine, owner_engine):
    # Codex pass 2: a run that died between the item and its note left the file refused for ever.
    sid = _seed(owner_engine, app_engine, client)
    from studybuddy_server.tools import _hash
    with student_scope(app_engine, sid) as c:              # the item a dead run left, with no note in it
        course = c.execute(text("SELECT course_id FROM enrolments WHERE student_id = :s LIMIT 1"), {"s": sid}).scalar_one()
        stale = c.execute(text("INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief, status) "
                               "VALUES (:s, 'notes', :c, :h, 'PHY-1021: A wrong guess', '{}', 'done') RETURNING id"),
                          {"s": sid, "c": course, "h": _hash("drive\x00" + FILE)}).scalar_one()
    assert _filed(app_engine, sid) == []
    assert _write(app_engine, sid)["version"] == 1
    assert _filed(app_engine, sid) == [FILE]
    assert _write(app_engine, sid) == {"already_filed": FILE}
    # Codex pass 3: the dead run's item is replaced, never reused, so its class and title are this run's,
    # and one file has exactly one note: no second version for a racing run to add.
    with student_scope(app_engine, sid) as c:
        items = c.execute(text("SELECT id, title, brief FROM work_items WHERE source_hash = :h"),
                          {"h": _hash("drive\x00" + FILE)}).all()
        assert len(items) == 1 and items[0].id != stale
        assert items[0].title == "PHY-1021: Membranes" and items[0].brief["drive_file"] == FILE
        assert c.execute(text("SELECT count(*) FROM submissions WHERE item_id = :i"), {"i": items[0].id}).scalar_one() == 1


def test_a_class_that_runs_past_midnight_is_never_taken_as_ended(client, app_engine, owner_engine, monkeypatch):
    # Codex pass 3: dashboard.expand keeps the end on the start's date, so 23:30-00:30 looked over by noon.
    from datetime import datetime as dt
    from types import SimpleNamespace as Session

    from studybuddy_server import helper
    sid = _seed(owner_engine, app_engine, client)
    late = Session(summary="AST-1001 — Night Sky", start=dt(2026, 9, 16, 23, 30), end=dt(2026, 9, 16, 0, 30))
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: [late])
    assert _place(app_engine, sid, "2026-09-16T12:00:00-04:00")["course"] is None


def test_a_save_in_the_hour_the_clocks_go_back_is_never_placed_by_guess(client, app_engine, owner_engine, monkeypatch):
    # Codex pass 4: wall clocks repeat 01:00-02:00 on 1 Nov 2026, so the second 01:05 looked before a class that
    # ended at the first 01:20, and Physics was returned for a Calculus lecture.
    from datetime import datetime as dt
    from types import SimpleNamespace as Session

    from studybuddy_server import helper
    sid = _seed(owner_engine, app_engine, client)
    day = [Session(summary="PHY-1021 — Physics I", start=dt(2026, 11, 1, 0, 0), end=dt(2026, 11, 1, 0, 45)),
           Session(summary="MAT-1411 — Calculus", start=dt(2026, 11, 1, 1, 10), end=dt(2026, 11, 1, 1, 20))]
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: day)
    got = _place(app_engine, sid, "2026-11-01T01:05:00-05:00")
    assert got["course"] is None and got["choices"]
    # A day whose classes end outside that hour, and the night the clocks go forward, place as any other day.
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: day[:1])
    assert _place(app_engine, sid, "2026-11-01T03:00:00-05:00")["course"] == "PHY-1021"
    spring = [Session(summary="PHY-1021 — Physics I", start=dt(2027, 3, 14, 0, 0), end=dt(2027, 3, 14, 1, 30))]
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: spring)
    assert _place(app_engine, sid, "2027-03-14T03:30:00-04:00")["course"] == "PHY-1021"


def test_classes_ending_in_the_repeated_hour_are_not_ordered_by_their_wall_clock(client, app_engine, owner_engine,
                                                                                 monkeypatch):
    # Codex pass 5: Physics ends at the first 01:50, Calculus at the second 01:20, so Calculus ended last,
    # but by the wall clock Physics looks later. A save after both must not pick Physics.
    from datetime import datetime as dt
    from types import SimpleNamespace as Session

    from studybuddy_server import helper
    sid = _seed(owner_engine, app_engine, client)
    day = [Session(summary="PHY-1021 — Physics I", start=dt(2026, 11, 1, 1, 30), end=dt(2026, 11, 1, 1, 50)),
           Session(summary="MAT-1411 — Calculus", start=dt(2026, 11, 1, 1, 5), end=dt(2026, 11, 1, 1, 20))]
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: day)
    got = _place(app_engine, sid, "2026-11-01T02:10:00-05:00")
    assert got["course"] is None and got["choices"]


def test_the_suggestion_comes_with_the_days_earlier_classes_first_for_the_agent_to_check(client, app_engine,
                                                                                        owner_engine, monkeypatch):
    # Live on Ari's account, 2026-10-07: an American Politics lecture (15:00-16:15) saved at 18:39, after Physics
    # (16:30-17:45) ended, was suggested as Physics with no choices. The agent checks the suggestion against the
    # lecture's subject, so every class comes with it, that day's ended classes first, latest first.
    import uuid as _uuid
    from datetime import datetime as dt
    from types import SimpleNamespace as Session

    from studybuddy_server import helper
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        pol = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                             "VALUES (:u, :c, 'POL-1101-241', 'Intro to American Politics') RETURNING id"),
                        {"u": uni, "c": 950000 + _uuid.uuid4().int % 900_000_000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": pol})
    day = [Session(summary="POL-1101 — Intro to American Politics", start=dt(2026, 10, 7, 15), end=dt(2026, 10, 7, 16, 15)),
           Session(summary="PHY-1021 — Physics I", start=dt(2026, 10, 7, 16, 30), end=dt(2026, 10, 7, 17, 45))]
    monkeypatch.setattr(helper, "_sessions", lambda engine, sid, d: day)
    got = _place(app_engine, sid, "2026-10-07T22:39:49Z")
    assert got["course"] == "PHY-1021"
    assert [c.split(" · ")[0] for c in got["choices"]] == ["PHY-1021", "POL-1101"]
    told = mcp.INSTRUCTIONS
    assert "suggestion" in told and "subject" in told


def test_a_transcript_pasted_into_the_chat_is_placed_the_same_way_at_the_time_it_is_shared(client, app_engine,
                                                                                          owner_engine):
    # Ari, 2026-10-07: the in-chat path (PR 60) still filed by "the class that ended last before it was shared",
    # the rule that put a politics lecture under Physics. It now asks lecture_class with no time: StudyBuddy takes now.
    sid = _seed(owner_engine, app_engine, client)
    got = tools.call(app_engine, sid, "studybuddy_read", {"what": "lecture_class"})
    assert set(got) == {"course", "choices"} and got["choices"] == ["PHY-1021 · Physics I"]
    told = mcp.INSTRUCTIONS
    pasted = told[told.index("A lecture transcript shared into the conversation"):]
    pasted = pasted[:pasted.index("When the student hands you a class's syllabus")]
    assert "ended last" not in pasted and "lecture_class" in pasted and "subject" in pasted
