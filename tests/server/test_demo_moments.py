"""The reviewer's demo term (2026-11-22): four student moments a real chat with the StudyBuddy connector can show on
invented classes. Each test asks through /mcp, as the reviewer's own Claude would, and reads what the seed filled."""
from datetime import date, timedelta

import pytest
from sqlalchemy import text

from studybuddy_server import campus, demo
from tests.server.latex_papers import KEY, PAPER, compiles  # noqa: F401
from tests.server.test_connector import _connect, _tool
from tests.server.test_reviewer import _client, _post


def _reviewer(owner_engine, app_engine, migrated_db):
    cl = _client(app_engine, migrated_db)
    sid = demo.seed_reviewer(owner_engine)
    _post(cl, {"email": demo.REVIEWER_EMAIL, "password": "correct horse battery staple"})
    _, tok = _connect(cl)
    return cl, tok["access_token"], sid


def _read(cl, tok, what, **args):
    got, err = _tool(cl, tok, "studybuddy_read", {"what": what, "args": args})
    assert not err, got
    return got


@pytest.mark.parametrize("weekday", range(7))
def test_the_missed_lecture_is_the_last_tuesday_before_the_seed_day(weekday):
    today = date(2030, 1, 7) + timedelta(days=weekday)          # 2030-01-07 is a Monday
    tue = demo.last_tuesday(today)
    assert tue.weekday() == 1 and timedelta(days=1) <= today - tue <= timedelta(days=7)


def test_whats_due_spans_all_four_classes_this_week(owner_engine, app_engine, migrated_db):
    cl, tok, sid = _reviewer(owner_engine, app_engine, migrated_db)
    today, _ = _tool(cl, tok, "get_today")
    owed = today["owed"]
    assert {o["course"] for o in owed} == {"BIO-101", "ECO-101", "WRI-101", "HIS-101"}, owed
    assert any("Midterm" in o["title"] for o in owed if o["course"] == "ECO-101")
    day = campus.today(app_engine, sid)
    assert all(day <= date.fromisoformat(o["due"][:10]) <= day + timedelta(days=7) for o in owed)
    cal, err = _tool(cl, tok, "get_calendar", {"days": 7})
    assert not err and any(e["summary"].startswith("BIO-101") and not e["all_day"] for e in cal["events"]), cal
    courses, err = _tool(cl, tok, "get_courses")
    eco = next(c for c in courses if c["code"] == "ECO-101")
    assert not err and eco["has_syllabus"] and eco["grading"] and eco["meeting_times"]


def test_a_practice_exam_comes_from_the_eco_notes_and_is_marked_against_its_key(
        owner_engine, app_engine, migrated_db, compiles):
    cl, tok, _ = _reviewer(owner_engine, app_engine, migrated_db)
    notes = _read(cl, tok, "finished", kind="notes", course="ECO-101")["finished"]
    assert {"Supply and demand", "Elasticity", "Price controls"} <= {n["title"].split(": ", 1)[1] for n in notes}
    hits = _read(cl, tok, "search", q="price elasticity", course="ECO-101")["results"]
    assert hits and all(h["course"] == "ECO-101" for h in hits)
    assert "layout" in _read(cl, tok, "mock_layout")
    paper, err = _tool(cl, tok, "studybuddy_write", {"what": "mock_exam", "args": {
        "course": "ECO-101", "title": "Midterm practice paper", "paper": PAPER, "answer_key": KEY}})
    assert not err, paper
    back = _read(cl, tok, "finished", id=paper["id"])
    assert back["kind"] == "mock_exam" and back["answer_key_markdown"] == KEY


def test_a_missed_bio_lecture_has_its_notes_and_quiz(owner_engine, app_engine, migrated_db):
    cl, tok, sid = _reviewer(owner_engine, app_engine, migrated_db)
    notes = _read(cl, tok, "finished", kind="notes", course="BIO-101")["finished"]
    resp = next(n for n in notes if "Cellular respiration" in n["title"])
    tue = demo.last_tuesday(campus.today(app_engine, sid))
    assert date.fromisoformat(resp["written_at"][:10]) in (tue, tue + timedelta(days=1))   # campus evening, UTC date
    one = _read(cl, tok, "finished", id=resp["id"])
    assert "glycolysis" in one["markdown"].lower() and len(one["quiz"]) >= 5


def test_the_essay_has_a_prompt_and_a_rubric_and_nothing_is_written_for_it(owner_engine, app_engine, migrated_db):
    cl, tok, sid = _reviewer(owner_engine, app_engine, migrated_db)
    with owner_engine.begin() as c:
        essay = c.execute(text("SELECT id FROM work_items WHERE student_id = :s AND kind = 'homework' "
                               "AND title LIKE 'WRI-101:%'"), {"s": sid}).scalar_one()
    item, err = _tool(cl, tok, "get_item", {"id": str(essay)})
    assert not err, item
    brief = item["brief"]
    assert "persuasive" in brief["prompt_html"].lower() and len(brief["rubric"]) == 4
    assert {r["criterion"] for r in brief["rubric"]} >= {"Thesis", "Counterargument"}
    with owner_engine.begin() as c:
        assert not c.execute(text("SELECT count(*) FROM submissions WHERE item_id = :i"), {"i": essay}).scalar()


def test_a_reseed_after_a_filed_paper_starts_the_term_clean(owner_engine, app_engine, migrated_db, compiles):
    cl, tok, sid = _reviewer(owner_engine, app_engine, migrated_db)
    _, err = _tool(cl, tok, "studybuddy_write", {"what": "mock_exam", "args": {
        "course": "ECO-101", "title": "Midterm practice paper", "paper": PAPER, "answer_key": KEY}})
    assert not err
    # What one reviewer's chat leaves behind (Codex gate pass 1): the next reviewer must not meet it.
    _, err = _tool(cl, tok, "studybuddy_write", {"what": "remember", "args": {"kind": "constraint", "text": "Works Tuesday evenings."}})
    assert not err
    _, err = _tool(cl, tok, "submit_prior_gpa", {"gpa": 3.1, "credits": 30})
    assert not err

    def counts():
        with owner_engine.begin() as c:
            return {t: c.execute(text(f"SELECT count(*) FROM {t} WHERE student_id = :s"), {"s": sid}).scalar()
                    for t in ("work_items", "submissions", "cards", "canvas_snapshots", "student_readings", "events",
                              "student_memory", "agent_calls")}
    demo.seed_reviewer(owner_engine)
    once = counts()
    assert once["student_memory"] == 0 and once["agent_calls"] == 0
    demo.seed_reviewer(owner_engine)
    assert counts() == once
    with owner_engine.begin() as c:
        assert c.execute(text("SELECT prior_gpa FROM student_facts WHERE student_id = :s"), {"s": sid}).scalar() is None
    with owner_engine.begin() as c:
        assert not c.execute(text("SELECT count(*) FROM submissions WHERE student_id = :s AND kind = 'mock_exam'"),
                             {"s": sid}).scalar()


def test_a_reseed_undoes_what_a_reviewer_changed_about_the_account(owner_engine, app_engine, migrated_db):
    """Codex gate pass 2: a class one reviewer hid, or a setting they changed, must not greet the next one."""
    cl, tok, sid = _reviewer(owner_engine, app_engine, migrated_db)
    _, err = _tool(cl, tok, "studybuddy_write", {"what": "hide_course", "args": {"course": "WRI-101"}})
    assert not err
    with owner_engine.begin() as c:
        c.execute(text("UPDATE preferences SET goal = 'understand', agent_name = 'Zed', "
                       "lectures_declined_at = now() WHERE student_id = :s"), {"s": sid})
    demo.seed_reviewer(owner_engine)
    _post(cl, {"email": demo.REVIEWER_EMAIL, "password": "correct horse battery staple"})
    _, tok = _connect(cl)            # the reseed signed the last browser and agent out
    today, err = _tool(cl, tok["access_token"], "get_today")
    assert not err and "WRI-101" in {o["course"] for o in today["owed"]}
    with owner_engine.begin() as c:
        p = c.execute(text("SELECT goal, agent_name, lectures_declined_at FROM preferences WHERE student_id = :s"),
                      {"s": sid}).one()
    assert tuple(p) == ("maintain", None, None)


def test_every_table_a_reseed_keeps_still_exists(owner_engine):
    """The reset clears every per-student table but these; one renamed away would be cleared without a word."""
    with owner_engine.begin() as c:
        found = set(c.execute(text("SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' "
                                   "AND column_name = 'student_id'")).scalars())
    assert set(demo.KEPT_ON_RESEED) <= found


def test_a_reseed_revokes_and_forgets_a_google_account_a_reviewer_connected(owner_engine, app_engine):
    """Codex gate pass 3 (P1): one reviewer's Google grant must not carry their mail, calendar and Drive to the
    next. Revoked at Google when the reseed has the keys, and forgotten either way."""
    import base64
    import os

    from studybuddy_server import crypto, google_mirror
    keys = crypto.MasterKeys.from_env("k1:" + base64.b64encode(os.urandom(32)).decode())
    sid = demo.seed_reviewer(owner_engine)
    google_mirror.store(app_engine, keys, sid, "refresh-a", "a@gmail.com")
    revoked = []
    demo.seed_reviewer(owner_engine, keys=keys, post=lambda url, data, timeout: revoked.append(data["token"]))
    assert revoked == ["refresh-a"] and google_mirror.status(app_engine, sid) == (None, None)
    google_mirror.store(app_engine, keys, sid, "refresh-b", "b@gmail.com")
    demo.seed_reviewer(owner_engine)
    with owner_engine.begin() as c:
        row = c.execute(text("SELECT google_refresh, google_email, google_scopes, google_status FROM student_secrets "
                             "WHERE student_id = :s"), {"s": sid}).one()
    assert tuple(row) == (None, None, None, None)
