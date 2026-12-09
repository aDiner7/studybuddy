"""Tools for a student's own Claude beyond the nightly queue (plans of
2026-10-02): get_today, what is owed and what the agent wrote, read without
being taken for an agent asking for work; and notes_brief with
submit_handed_notes, for a file or transcript the student hands to Claude,
whose notes are filed at once and whose text never reaches StudyBuddy."""
from datetime import date, datetime

import json
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import calls, helper, tools, upload
from studybuddy_server.dashboard import CAMPUS
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401

WORDS = " ".join(["lecture"] * 2000)


def _recordings(app_engine, sid) -> int:
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT count(*) FROM recordings")).scalar_one()


GOOD = {"course": "PHY-1021", "chapter": "Membranes",
        "notes_markdown": "## Takeaway\n\nForce moves mass.\n\n## Core ideas\n\n### Why?",
        "quiz": [{"question": "Why does F = ma?", "answer": "Newton"}] + [
            {"question": f"What is rule {n} of motion?", "answer": "a"} for n in range(2, 6)],
        "mermaid": ["flowchart TD\n  A[Force] --> B[Acceleration]"]}


def _items(app_engine, sid, title="PHY-1021: Membranes"):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT id, status, brief FROM work_items WHERE title = :t"), {"t": title}).all()


def test_the_brief_for_what_the_student_handed_over_says_how_and_stores_nothing(client, app_engine, owner_engine):
    import pytest

    from studybuddy_server import staging
    sid = _seed(owner_engine, app_engine, client)
    got = tools.call(app_engine, sid, "notes_brief", {"course": "phy-1021 · Physics I", "chapter": "Membranes"})
    assert (got["course"], got["chapter"], got["from_lecture"]) == ("PHY-1021", "Membranes", False)
    assert got["format"] == staging.NOTES_FORMAT and got["private"] == staging.PRIVATE_NOTE
    assert "submit_handed_notes" in got["then"]
    assert _items(app_engine, sid) == [], "a brief opens nothing"
    with pytest.raises(tools.ToolError, match="not one of this student's classes: PHY-1021"):
        tools.call(app_engine, sid, "notes_brief", {"course": "ECO-1010", "chapter": "Supply"})


def test_notes_written_from_a_handed_file_are_filed_at_once_and_nothing_raw_is_kept(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    got = tools.call(app_engine, sid, "submit_handed_notes", {**GOOD, "from_lecture": True})
    assert got["version"] == 1 and got["duplicate"] is False
    (item,) = _items(app_engine, sid)
    assert item.status == "done" and item.brief["handed"] is True and "materials" not in item.brief
    with student_scope(app_engine, sid) as c:
        sub = c.execute(text("SELECT kind, meta FROM submissions WHERE item_id = :i"), {"i": item.id}).one()
        assert c.execute(text("SELECT count(*) FROM uploads")).scalar_one() == 0
    assert sub.kind == "notes" and sub.meta["chapter"] == "Membranes" and sub.meta["from_lecture"] is True
    assert _recordings(app_engine, sid) == 0, "the transcript stayed in the student's Claude"
    assert tools.call(app_engine, sid, "list_work", {}) == [], "it was never in the queue"
    # The same chapter again is the same note, a version on: one chapter, one note.
    again = tools.call(app_engine, sid, "submit_handed_notes",
                       {**GOOD, "chapter": "  membranes ", "notes_markdown": GOOD["notes_markdown"] + "\n\nMore."})
    assert again["version"] == 2 and len(_items(app_engine, sid)) == 1
    # It is a note like any other: its quiz becomes cards, and the pages draw with it there.
    from studybuddy_server import srs
    made, _ = srs.build_cards(app_engine, sid, datetime.now(CAMPUS).date())
    assert made >= 5 and client.get("/").status_code == 200


def test_handed_notes_are_refused_by_submit_notes_own_rules_and_then_nothing_is_left(client, app_engine, owner_engine):
    import pytest
    sid = _seed(owner_engine, app_engine, client)
    with pytest.raises(tools.ToolError, match="invalid arguments: notes_markdown"):
        tools.call(app_engine, sid, "submit_handed_notes", {**GOOD, "notes_markdown": "# Membranes"})
    with pytest.raises(tools.ToolError, match="invalid arguments: quiz"):
        tools.call(app_engine, sid, "submit_handed_notes", {**GOOD, "quiz": GOOD["quiz"][:2]})
    with pytest.raises(tools.ToolError, match="not one of this student's classes"):
        tools.call(app_engine, sid, "submit_handed_notes", {**GOOD, "course": "ECO-1010"})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM work_items WHERE brief ? 'handed'")).scalar_one() == 0


def test_the_handed_tools_wait_for_the_free_week_and_the_agent_is_told_of_them(client, app_engine, owner_engine):
    from studybuddy_server import mcp
    listed = {t["name"]: t for t in tools.describe()}
    assert listed["notes_brief"]["annotations"] == {"readOnlyHint": True}
    assert listed["submit_handed_notes"]["annotations"] == {"readOnlyHint": False}
    assert {"notes_brief", "submit_handed_notes"} <= tools.DRAFTING
    assert "submit_lecture" not in tools.REGISTRY, "a raw transcript is not stored for later from Claude"
    assert "notes_brief" in mcp.INSTRUCTIONS and "submit_handed_notes" in mcp.INSTRUCTIONS
    assert "Take every reading and file from get_item" in mcp.INSTRUCTIONS, "the rule for the queue stands"


def test_today_says_what_is_owed_and_what_was_written(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = now() WHERE student_id = :s AND kind = 'notes'"), {"s": sid})
        c.execute(text("UPDATE canvas_snapshots SET payload = jsonb_set(payload, '{due_at}', to_jsonb(to_char("
                       "now() + interval '2 days', 'YYYY-MM-DD\"T\"HH24:MI:SS\"Z\"'))) "
                       "WHERE student_id = :s AND endpoint = 'assignments'"), {"s": sid})
    got = tools.call(app_engine, sid, "get_today", {})
    assert got["date"] == datetime.now(CAMPUS).date().isoformat() and got["agent_name"] == "Finn"
    assert [(o["course"], o["title"], o["draft"]) for o in got["owed"]] == [("PHY-1021", "Problem set 2", True)]
    assert got["owed"][0]["due"] and got["owed"][0]["url"].endswith("/assignments/5")
    assert {(w["title"], w["kind"]) for w in got["wrote"]} == {("PHY-1021: Chapter 2", "notes"),
                                                               ("PHY-1021: Problem set 2", "doc")}   # the seed's draft is new too
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET created_at = now() - interval '2 days' WHERE student_id = :s"), {"s": sid})
    assert tools.call(app_engine, sid, "get_today", {})["wrote"] == [], "a day old is not last night's"


def test_today_is_read_only_and_is_not_an_agent_asking_for_work(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    listed = {t["name"]: t for t in tools.describe()}
    assert listed["get_today"]["annotations"] == {"readOnlyHint": True}
    assert "get_today" not in tools.DRAFTING
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET status = 'queued', created_at = now() - interval '6 hours' "
                       "WHERE student_id = :s AND kind = 'notes'"), {"s": sid})
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) "
                       "VALUES (:s, now() - interval '5 hours', 'get_today', true)"), {"s": sid})
        assert calls.today(c, sid)["idle_at"] is None, "a page that looked is not a run that failed"
        assert calls.alert_lines(c, datetime.now(CAMPUS)) == []
        c.execute(text("INSERT INTO agent_calls (student_id, at, tool, ok) "
                       "VALUES (:s, now() - interval '5 hours', 'list_work', true)"), {"s": sid})
        assert calls.today(c, sid)["idle_at"] is not None, "the control: list_work is"


# ---- slice 2: a card and its four grades


def _card(app_engine, sid, question="What is F?\nA) ma\nB) mv", answer="ma", due="2026-09-14", tag="c1"):
    with student_scope(app_engine, sid) as c:
        return c.execute(text(
            "INSERT INTO cards (student_id, item_id, card_hash, question, answer, due_on) "
            "SELECT :s, id, :h, :q, :a, :d FROM work_items WHERE student_id = :s AND kind = 'notes' LIMIT 1 "
            "RETURNING id"), {"s": sid, "h": tag, "q": question, "a": answer, "d": due}).scalar_one()


def _due_on(app_engine, sid, card):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT due_on FROM cards WHERE id = :i"), {"i": card}).scalar_one()


def test_the_due_cards_come_with_their_choices_apart_and_where_they_are_from(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    card = _card(app_engine, sid)
    _card(app_engine, sid, question="Not yet", due="2999-01-01", tag="c2")
    got = tools.call(app_engine, sid, "get_cards", {})
    assert got == {"due": 1, "by_course": {"PHY-1021": 1},
                   "cards": [{"id": str(card), "question": "What is F?", "choices": ["ma", "mv"],
                              "answer": "ma", "course": "PHY-1021", "lecture": "Chapter 2"}]}
    assert tools.call(app_engine, sid, "get_cards", {"course": "phy-1021"})["due"] == 1
    assert tools.call(app_engine, sid, "get_cards", {"course": "ECO-1010"})["due"] == 0


def test_a_class_is_found_by_its_name_and_the_count_is_per_class(client, app_engine, owner_engine):
    # Live, 2026-10-04: Finn read 20 of 59 due cards, saw no Econ among them, and told the student none was due.
    sid = _seed(owner_engine, app_engine, client)
    card = _card(app_engine, sid)
    for asked in ("physics", "Physics I", "PHY 1021"):
        got = tools.call(app_engine, sid, "get_cards", {"course": asked})
        assert (got["due"], [c["id"] for c in got["cards"]]) == (1, [str(card)]), asked
    with pytest.raises(tools.ToolError, match="No class matches 'biology'. The classes: PHY-1021 Physics I"):
        tools.call(app_engine, sid, "get_cards", {"course": "biology"})


def test_the_whole_deck_is_there_to_quiz_from(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    _card(app_engine, sid)
    later = _card(app_engine, sid, question="Not yet", due="2999-01-01", tag="c2")
    got = tools.call(app_engine, sid, "get_cards", {"course": "physics", "all": True})
    assert (got["due"], got["deck"]) == (1, 2) and str(later) in [c["id"] for c in got["cards"]]
    assert "deck" not in tools.call(app_engine, sid, "get_cards", {}), "the due queue as it was"
    for n in range(60):
        _card(app_engine, sid, question=f"Q{n}", due="2999-01-01", tag=f"d{n}")
    first = tools.call(app_engine, sid, "get_cards", {"course": "PHY1021", "all": True})
    rest = tools.call(app_engine, sid, "get_cards", {"course": "phy 1021", "all": True, "skip": first["next_skip"]})
    assert (first["deck"], len(first["cards"]), first["next_skip"]) == (62, 50, 50)
    assert len(rest["cards"]) == 12 and "next_skip" not in rest, "the whole deck, 50 at a time"
    assert len({c["id"] for c in first["cards"] + rest["cards"]}) == 62



def test_a_deck_of_long_cards_comes_whole_in_pages_that_lose_none(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    made = {str(_card(app_engine, sid, question=f"Q{n} " + "w" * 1990, answer="a" * 3990, due="2999-01-01",
                      tag=f"L{n}")) for n in range(12)}
    seen, skip, pages = [], 0, 0
    while True:
        page = tools.call(app_engine, sid, "get_cards", {"course": "PHY-1021", "all": True, "skip": skip})
        assert len(json.dumps(page).encode()) < 30_000, "under what the Ask window reads uncut"
        seen += [c["id"] for c in page["cards"]]
        pages += 1
        if "next_skip" not in page:
            break
        skip = page["next_skip"]
    assert sorted(seen) == sorted(made) and pages > 1, "every card once"
    huge = _card(app_engine, sid, question="Pick one\n" + "\n".join(f"{x}) " + "c" * 4000 for x in "ABCDEFGH"),
                 answer="a" * 3990, due="2999-01-01", tag="huge")
    pages = []
    skip = 0
    while True:
        page = tools.call(app_engine, sid, "get_cards", {"course": "PHY-1021", "all": True, "skip": skip})
        pages.append(page)
        if "next_skip" not in page:
            break
        skip = page["next_skip"]
    assert all(len(json.dumps(p, ensure_ascii=False).encode()) < 30_000 for p in pages)
    (big,) = [c for p in pages for c in p["cards"] if c["id"] == str(huge)]
    assert big["cut"] is True and len(big["choices"]) == 8
    emoji = _card(app_engine, sid, question="\U0001F600" * 2000 + "\n" + "\n".join(f"{x}) " + "\U0001F600" * 4000
                                                                       for x in "ABCDEFGH"),
                  answer='"\\' * 1995, due="2999-01-01", tag="emoji")
    page = tools.call(app_engine, sid, "get_cards", {"course": "PHY-1021", "all": True, "skip": 13})
    assert str(emoji) in [c["id"] for c in page["cards"]]
    assert len(json.dumps(page, ensure_ascii=False).encode()) < 30_000, "bytes, not characters"
    many = tools._fitted({"id": "x", "course": "PHY-1021", "lecture": "Ch 1", "question": "q", "answer": "a",
                          "choices": ["A) "] * 4002})
    assert many["cut"] is True and len(many["choices"]) <= 10 and tools._bytes(many) <= tools.CARD_PAGE_BYTES // 2
    stuck = tools._fitted({"id": "x", "course": "PHY-1021", "lecture": "L" * 20_000, "question": "q", "answer": "a",
                           "choices": []})
    assert stuck["id"] == "x" and stuck["cut"] is True and tools._bytes(stuck) <= tools.CARD_PAGE_BYTES // 2, \
        "ends even when nothing can be halved"


def test_physics_i_is_never_physics_ii(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    with owner_engine.begin() as c:
        uni = c.execute(text("SELECT id FROM universities WHERE slug='yu'")).scalar_one()
        two = c.execute(text("INSERT INTO courses (university_id, canvas_course_id, code, name) "
                             "VALUES (:u, :c, 'PHY-1022-261', 'Physics II') RETURNING id"),
                        {"u": uni, "c": 950000 + uuid.uuid4().int % 900_000_000}).scalar_one()
    with student_scope(app_engine, sid) as c:
        c.execute(text("INSERT INTO enrolments (student_id, course_id) VALUES (:s, :c)"), {"s": sid, "c": two})
    assert tools._class_code(app_engine, sid, "Physics I (PHY 1021)") == "PHY-1021"
    assert tools._class_code(app_engine, sid, "physics i") == "PHY-1021"
    assert tools._class_code(app_engine, sid, "Physics II") == "PHY-1022"
    with pytest.raises(tools.ToolError, match="More than one class matches 'physics'"):
        tools._class_code(app_engine, sid, "physics")


def test_a_grade_moves_the_card_by_the_review_pages_own_rule(client, app_engine, owner_engine):
    sid = _seed(owner_engine, app_engine, client)
    good, easy = _card(app_engine, sid), _card(app_engine, sid, question="Units of F?", answer="N", tag="c2")
    today = datetime.now(CAMPUS).date()
    assert tools.call(app_engine, sid, "grade_card", {"card_id": str(good), "grade": "good"}) == {"graded": True, "due": 1}
    assert (_due_on(app_engine, sid, good) - today).days == 4, "a first Good is four days"
    assert tools.call(app_engine, sid, "grade_card", {"card_id": str(easy), "grade": "easy"}) == {"graded": True, "due": 0}
    assert _due_on(app_engine, sid, easy) == date.max, "Easy is never due again"


def test_a_grade_is_refused_for_a_word_that_is_not_one_and_a_card_that_is_not_theirs(
        client, app_engine, owner_engine, two_students):
    import uuid

    import pytest
    sid = _seed(owner_engine, app_engine, client)
    card = _card(app_engine, sid)
    with pytest.raises(tools.ToolError, match="invalid arguments: grade"):
        tools.call(app_engine, sid, "grade_card", {"card_id": str(card), "grade": "fine"})
    for who, which in ((two_students[1], card), (sid, uuid.uuid4())):
        with pytest.raises(tools.ToolError, match="no such card"):
            tools.call(app_engine, who, "grade_card", {"card_id": str(which), "grade": "good"})
    assert _due_on(app_engine, sid, card) == date(2026, 9, 14), "untouched"


def test_reading_cards_is_read_only_and_grading_is_not(client, app_engine, owner_engine):
    listed = {t["name"]: t for t in tools.describe()}
    assert listed["get_cards"]["annotations"] == {"readOnlyHint": True}
    assert listed["grade_card"]["annotations"] == {"readOnlyHint": False}
    assert not {"get_cards", "grade_card"} & tools.DRAFTING
    # The call log keeps `id` as a work item's: a card's id must not ride in under that name.
    assert "id" not in tools.REGISTRY["grade_card"][0].model_fields


def test_a_shared_transcript_is_filed_without_being_asked():
    # Ari, 2026-10-03: a lecture shared to Claude from Voice Memos is filed with no
    # instruction typed beside it, its class read from the day's timetable.
    from studybuddy_server import mcp
    told = mcp.INSTRUCTIONS
    assert "even with nothing typed beside it" in told
    assert "get_calendar" in told and "ask the student only when" in told
