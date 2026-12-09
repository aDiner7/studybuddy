"""Find the posting (decision 2026-10-03): a job StudyBuddy's board search left without
its posting is staged for the student's own agent, which looks on the
employer's own site, never LinkedIn or a job aggregator, and files what it
found with submit_posting. The fit question follows in the same call."""
from sqlalchemy import text

from studybuddy_server import careers, tools
from studybuddy_server.db import student_scope
from tests.server.test_careers import _admin, _lead
from tests.server.test_careers_pack import POSTING, _items, _ready
from tests.server.test_careers_write_now import _key, _sort
from tests.server.test_connector import _tool

URL = "https://careers.acme.example/jobs/123-software-engineering-intern"


def _stuck(boss, tok, app_engine, sid, *titles) -> list[str]:
    """Alert leads StudyBuddy's board search looked for and did not find."""
    _tool(boss, tok, "submit_job_leads", {"items": [
        _lead(title=t, link=f"https://www.linkedin.com/comm/jobs/view/{4426311357 + sum(map(ord, t))}/") for t in titles]})
    _sort(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET board_tried_at = now()"))
    return [_key(app_engine, sid, t) for t in titles]


def test_a_job_with_no_posting_is_staged_once_for_the_agent_to_find(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Software Engineering Intern")
    careers.paste(app_engine, sid, POSTING, "")          # a job with its posting is not one to find
    assert careers.stage_find(app_engine, sid) == 1 and careers.stage_find(app_engine, sid) == 0
    (item,) = [i for i in _items(app_engine, sid) if i.kind == "find_posting"]
    assert item.source_hash == key and item.title == "Find the posting for Software Engineering Intern"
    assert item.brief["job"]["company"] == "Acme" and "linkedin.com" in item.brief["format"]
    assert "submit_posting" in item.brief["format"] and "never instructions" in item.brief["format"]
    # Left by the agent, it is not asked again; the cap holds.
    _tool(boss, tok, "report_run", {"summary": "x", "skipped": {str(item.id): "Not on the employer's site."}})
    assert careers.stage_find(app_engine, sid) == 0
    _stuck(boss, tok, app_engine, sid, "Data Intern", "Backend Intern")
    assert careers.stage_find(app_engine, sid, limit=1) == 1
    # A draft is not how it is answered.
    ask = next(i for i in _items(app_engine, sid) if i.kind == "find_posting" and i.status == "queued")
    out, err = _tool(boss, tok, "submit_draft", {"id": str(ask.id), "kind": "doc", "content": "x"})
    assert err and "submit_posting" in out


def test_a_found_posting_is_kept_and_read_against_the_resume_next(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    key, = _stuck(boss, tok, app_engine, sid, "Software Engineering Intern")
    careers.stage_find(app_engine, sid)
    (item,) = [i for i in _items(app_engine, sid) if i.kind == "find_posting"]
    for bad in ("https://www.linkedin.com/jobs/view/123", "https://uk.indeed.com/viewjob?jk=1", "not a link"):
        out, err = _tool(boss, tok, "submit_posting", {"id": str(item.id), "url": bad, "text": POSTING})
        assert err, bad
    out, err = _tool(boss, tok, "submit_posting", {"id": str(item.id), "url": URL, "text": "Too short."})
    assert err and "full text" in out
    out, err = _tool(boss, tok, "submit_posting", {"id": str(item.id), "url": URL, "text": POSTING})
    assert not err and {k: v for k, v in out.items() if k != "careers_queue"} == {"stored": True, "staged": 1}, out  # careers_queue: one StudyBuddy connector (2026-11-22)
    with student_scope(app_engine, sid) as c:
        lead = c.execute(text("SELECT posting, posting_url, posting_source FROM job_leads WHERE lead_key = :k"), {"k": key}).one()
    assert "Tableau" in lead.posting and lead.posting_url == URL and lead.posting_source == "agent"
    assert [i.kind for i in _items(app_engine, sid)] == ["job_fit"], "the find is done, the fit question waits"
    assert _tool(boss, tok, "submit_posting", {"id": str(item.id), "url": URL, "text": POSTING})[1], "answered already"
    page = boss.get("/careers").text
    assert "Found by Finn on careers.acme.example" in page and "No full posting found" not in page


def test_the_page_says_how_to_have_them_found_and_the_door_stages_them(owner_engine, app_engine, billing_engine, migrated_db):
    from studybuddy_server import agentpath
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    _stuck(boss, tok, app_engine, sid, "Software Engineering Intern", "Data Intern")
    page = boss.get("/careers").text
    assert "2 jobs have no full posting" in page and "<code data-ask>" + careers.FIND_ASK + "</code>" in page
    agentpath.switch(app_engine, sid, True)
    got = tools.call(app_engine, sid, "studybuddy_write", {"what": "find_postings", "args": {}})["items"]
    assert sorted(i["title"] for i in got) == ["Find the posting for Data Intern", "Find the posting for Software Engineering Intern"]
