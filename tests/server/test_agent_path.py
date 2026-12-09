"""The agent path, an opt-in test (decision 2026-10-02): off for every
student until an admin turns it on. On it, the student's own agent sorts
their job leads and reads their syllabi, and StudyBuddy's own models skip them;
off it, StudyBuddy works exactly as before."""
import pytest
from sqlalchemy import event, text

from studybuddy_server import agentpath, careers, mcp, nightly, scorer, staging, tools
from studybuddy_server.db import shared_scope, student_scope
from tests.server.test_admin import _act, _admin, _log, _student
from tests.server.test_agent_reads_syllabus import SYL, _course
from tests.server.test_careers import PROFILE, FakeScorer, _lead, _on, _scores
from tests.server.test_connector import _connect, _sid, _sign_in, _tool, client  # noqa: F401  (client is a fixture)


def _sorting(answers: list[dict]) -> list[dict]:
    """The student's agent answering what leads_to_sort gave it: a sure fit for each."""
    return [{"key": j["key"], "role": "internship", "role_confidence": 0.95, "in_field": 0.95, "place_ok": 0.95}
            for j in answers]


def _careers_student(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    _on(app_engine, sid)
    careers.save_profile(app_engine, sid, scorer.Profile(**PROFILE))
    return sid, tok["access_token"]


def test_the_path_is_off_until_it_is_turned_on(client, app_engine):
    sid, _ = _careers_student(client, app_engine)
    assert not agentpath.is_on(app_engine, sid)
    assert agentpath.switch(app_engine, sid, True) and agentpath.is_on(app_engine, sid)
    assert not agentpath.switch(app_engine, sid, True), "already on: nothing changed"
    assert agentpath.switch(app_engine, sid, False) and not agentpath.is_on(app_engine, sid)


def test_off_the_path_studybuddy_sorts_and_the_agent_is_given_nothing_to_sort(client, app_engine):
    sid, tok = _careers_student(client, app_engine)
    api = FakeScorer()
    careers.SCORER = api
    try:
        _tool(client, tok, "submit_job_leads", {"items": [_lead()]})
    finally:
        careers.SCORER = None
    assert api.calls == 1 and _scores(app_engine, sid)["Data Analyst Intern"][0], "sorted by StudyBuddy, as before"
    got = tools.call(app_engine, sid, "studybuddy_read", {"what": "leads_to_sort"})
    assert got["leads"] == [] and "not on the agent path" in got["why"]
    with pytest.raises(tools.ToolError, match="not on the agent path"):
        tools.call(app_engine, sid, "studybuddy_write", {"what": "sort_leads", "args": {"answers": _sorting([{"key": "x"}])}})
    assert "leads_to_sort" not in mcp.instructions(True) and "leads_to_sort" not in mcp.instructions(True, False)


def test_on_the_path_the_agent_sorts_and_studybuddy_asks_no_model(client, app_engine):
    sid, tok = _careers_student(client, app_engine)
    agentpath.switch(app_engine, sid, True)
    api = FakeScorer()
    careers.SCORER = api
    try:
        _tool(client, tok, "submit_job_leads", {"items": [_lead(), _lead(title="Quant Intern", link=None)]})
        assert careers.score_new(app_engine, sid, api, night=True) == 0
    finally:
        careers.SCORER = None
    assert api.calls == 0 and all(v == (None, None) for v in _scores(app_engine, sid).values())
    asked = tools.call(app_engine, sid, "studybuddy_read", {"what": "leads_to_sort"})
    assert len(asked["leads"]) == 2 and "place_ok" in asked["asks"]
    done = tools.call(app_engine, sid, "studybuddy_write", {"what": "sort_leads", "args": {"answers": _sorting(asked["leads"])}})
    assert done["sorted"] == 2 and set(done["bands"].values()) == {"pass"}
    # Stamped like StudyBuddy's own sort, so the page and the alerts read it the same, and switching off sorts nothing again.
    version = scorer.Profile(**PROFILE).version()
    assert {v[1] for v in _scores(app_engine, sid).values()} == {version}
    assert tools.call(app_engine, sid, "studybuddy_read", {"what": "leads_to_sort"})["leads"] == [], "sorted already"
    told = mcp.instructions(True, True)
    assert "leads_to_sort" in told and "sort_leads" in told and "leads_to_sort" not in mcp.instructions(False, True)


def test_an_answer_that_does_not_fit_is_refused_whole(client, app_engine):
    sid, tok = _careers_student(client, app_engine)
    agentpath.switch(app_engine, sid, True)
    _tool(client, tok, "submit_job_leads", {"items": [_lead(title=t, link=None) for t in ("A", "B")]})
    keys = [j["key"] for j in tools.call(app_engine, sid, "studybuddy_read", {"what": "leads_to_sort"})["leads"]]
    good = _sorting([{"key": k} for k in keys])
    write = lambda answers: tools.call(app_engine, sid, "studybuddy_write", {"what": "sort_leads", "args": {"answers": answers}})   # noqa: E731
    with pytest.raises(tools.ToolError, match="invalid arguments: answers"):
        write([{**good[0], "role_confidence": 1.4}])
    with pytest.raises(tools.ToolError, match="answered twice"):
        write([good[0], good[0]])
    with pytest.raises(tools.ToolError, match="not one of this student's leads"):
        write([good[0], {**good[0], "key": "someone-else"}])
    assert all(v == (None, None) for v in _scores(app_engine, sid).values()), "a refused answer stores none of it"
    assert write(good)["sorted"] == 2
    assert write([{**good[0], "in_field": 0.05}])["bands"] == {keys[0]: "hide"}, "sent again, a sort replaces the last"


SORT_QUERIES = (3, 5)     # leads_to_sort (the scope, the search, the leads), sort_leads (the Careers lock, PR 302, and one update for all)


def test_sorting_costs_the_same_however_many_leads(client, app_engine):
    sid, tok = _careers_student(client, app_engine)
    agentpath.switch(app_engine, sid, True)

    def counted(n: int) -> tuple[int, int]:
        _tool(client, tok, "submit_job_leads", {"items": [_lead(title=f"Job {n}-{i}", link=None) for i in range(n)]})
        queries: list[str] = []
        count = lambda *a: queries.append(a[2])     # noqa: E731
        event.listen(app_engine, "before_cursor_execute", count)
        try:
            asked = careers.leads_to_sort(app_engine, sid)["leads"]
            read = len(queries)
            careers.sort_leads(app_engine, sid, scorer.SortLeads(answers=_sorting(asked)))
        finally:
            event.remove(app_engine, "before_cursor_execute", count)
        return read, len(queries) - read
    one, many = counted(1), counted(60)
    assert one == many == SORT_QUERIES, f"lower SORT_QUERIES to {(one, many)}"


def test_on_the_path_the_night_finds_the_syllabus_stages_it_first_and_asks_no_model(owner_engine, app_engine, monkeypatch):
    import uuid
    from tests.server.test_ingest import FakeCanvas
    from tests.server.test_nightly import _api, _keys, _linked
    sid = _linked(owner_engine, app_engine, _keys())
    agentpath.switch(app_engine, sid, True)
    mine = SYL + f" Run {uuid.uuid4().hex}."     # the courses are shared by every test: count this test's rows alone
    api = _api(monkeypatch)       # it finds a syllabus too; the one below stands in its place
    monkeypatch.setattr("studybuddy_server.extraction.fetch_syllabus_text",
                        lambda canvas, cid: (mine + f" Course {cid}.", {"id": 9000 + int(cid) % 1000, "display_name": "syllabus.pdf"}))
    r = nightly.run_night(app_engine, sid, FakeCanvas(), api)
    assert r.status == "ok" and r.failed_step is None and api.calls == 0 and r.extracted == 0
    kinds = [w["kind"] for w in tools.call(app_engine, sid, "list_work", {})]
    assert kinds.count("syllabus") == 2 and kinds[:2] == ["syllabus", "syllabus"], "read the syllabus before the homework"
    with shared_scope(app_engine) as c:
        kept = c.execute(text("SELECT count(*) FROM course_materials WHERE kind = 'syllabus' AND text LIKE :t"),
                         {"t": mine + "%"}).scalar_one()
    assert kept == 2, "the text is on file, for a teacher's address to be matched against"


def _homework(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text(
            "INSERT INTO work_items (student_id, kind, course_id, source_hash, title, brief) "
            "SELECT :s, 'homework', course_id, 'hw-1', 'PHY-1021: Problem set 9', :b FROM enrolments WHERE student_id = :s "
            "RETURNING id"), {"s": sid, "b": '{"policy": {"mode": "UNKNOWN", "sentence": "stale", "note": "n"}, "assignment": "Problem set 9"}'}
        ).scalar_one()


def test_a_homework_brief_staged_with_a_policy_is_handed_out_without_it(client, app_engine, owner_engine):
    """StudyBuddy quotes no course AI policy (decision 2026-10-13), on the agent path or off it."""
    from tests.server.test_dashboard import _seed
    sid = _seed(owner_engine, app_engine, client)
    item = _homework(app_engine, sid)
    for on in (False, True):
        agentpath.switch(app_engine, sid, on)
        assert tools.call(app_engine, sid, "get_item", {"id": str(item)})["brief"] == {"assignment": "Problem set 9"}


def test_settings_says_a_syllabus_is_waiting_for_the_agent(client, app_engine, owner_engine):
    from tests.server.test_dashboard import _seed
    sid = _seed(owner_engine, app_engine, client)
    with shared_scope(app_engine) as c:      # a course nobody has read
        c.execute(text("UPDATE courses SET current_extract_id = NULL WHERE id = :c"), {"c": _course(app_engine, sid)})
    assert "no readable syllabus, upload one" in client.get("/").text
    assert staging.stage_syllabus(app_engine, sid, {_course(app_engine, sid): SYL}) == 1
    page = client.get("/").text
    assert "Finn reads the syllabus on its next run" in page and "no readable syllabus, upload one" not in page


def test_an_admin_puts_an_account_on_the_path_and_takes_it_off(owner_engine, app_engine, billing_engine, migrated_db):
    import uuid
    sid = _student(owner_engine, f"t{uuid.uuid4().hex[:6]}@y.edu", state="active")
    cl, admin_email = _admin(migrated_db, app_engine, billing_engine)
    # The page has no switch since 2026-10-03; the action stays, behind the shelved path.
    page = _act(cl, sid, "path_on", confirm=False)
    assert "StudyBuddy's own models skip them" in page.text and not agentpath.is_on(app_engine, sid), "the first press changes nothing"
    done = _act(cl, sid, "path_on")
    assert done.status_code == 303 and agentpath.is_on(app_engine, sid)
    assert _act(cl, sid, "path_off").status_code == 303 and not agentpath.is_on(app_engine, sid)
    assert [a for a, _ in _log(billing_engine, sid)] == ["path_off", "path_on"]


# The shelved old path is tested as it ran: new accounts start off the agent path (decision 2026-10-03).
pytestmark = pytest.mark.usefixtures("old_path")
