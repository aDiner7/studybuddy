"""Finn reads everything StudyBuddy holds for the student (Ari, 2026-10-03: asked
about Careers, Finn said StudyBuddy had none): Careers and the Inbox are reads behind
studybuddy_read."""
from sqlalchemy import text

from studybuddy_server import agentpath, careers, tools
from tests.server.test_careers import _admin, _lead
from tests.server.test_careers_pack import POSTING, _ready
from tests.server.test_connector import _tool


def test_careers_and_the_inbox_are_reads_finn_has(owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, tok = _ready(boss, app_engine)
    careers.paste(app_engine, sid, POSTING, "")
    _tool(boss, tok, "submit_job_leads", {"items": [_lead(title="Software Engineering Intern")]})
    agentpath.switch(app_engine, sid, True)
    got = tools.call(app_engine, sid, "studybuddy_read", {"what": "careers"})
    assert got["careers_on"] and got["resume"]["file"] == "resume.txt" and got["resume"]["lines_ticked"] == 3
    titles = {j["title"]: j for j in got["jobs"]}
    assert set(titles) == {"Summer Analyst, Investment Banking", "Software Engineering Intern"}
    assert titles["Summer Analyst, Investment Banking"]["full_posting"] is True
    assert all(j["key"] for j in got["jobs"]), "StudyBuddy's own key: Ask watches each lead by it"
    said = str(got)
    assert "Tableau" not in said and "dana.levi@example.edu" not in said, "never a posting's or the resume's words"
    with owner_engine.begin() as c:                   # StudyBuddy's messages are written by the owner role
        c.execute(text("INSERT INTO messages (student_id, batch, body) VALUES (:s, gen_random_uuid(), 'Welcome to StudyBuddy')"), {"s": sid})
    inbox = tools.call(app_engine, sid, "studybuddy_read", {"what": "inbox"})
    assert [m["body"] for m in inbox["studybuddy_messages"]] == ["Welcome to StudyBuddy"] and inbox["school_mail"] == []
    careers.switch(app_engine, sid, False)
    assert tools.call(app_engine, sid, "studybuddy_read", {"what": "careers"})["careers_on"] is False


