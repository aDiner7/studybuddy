"""Company research (decision 2026-10-19): the agent researches a company once before writing for it, files a short
note with its public sources, and every Careers brief at that company carries it for 30 days."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import text

from studybuddy_server import careers_mcp, careers_research
from studybuddy_server.db import student_scope
from tests.server.test_careers_fill import _job
from tests.server.test_careers_pack import _items
from tests.server.test_connector import _tool

pytestmark = pytest.mark.usefixtures("old_path")       # the pack's set-up is the old path's (test_careers_fill)

NOTE = {"note": "Acme builds risk models for regional banks; its engineering blog describes a move to Rust.",
        "sources": ["https://acme.example/about", "https://acme.example/blog/rust"]}


def _resume_item(owner_engine, app_engine, sid):
    """The job's tailored-resume item, at a named company (a pasted posting leaves the company blank)."""
    item = next(str(i.id) for i in _items(app_engine, sid) if i.kind == "tailored_resume")
    with owner_engine.begin() as c:
        c.execute(text("UPDATE work_items SET brief = jsonb_set(brief, '{job,company}', '\"Acme\"') WHERE student_id = :s"),
                  {"s": sid})
    return item


def test_a_brief_asks_for_research_first_then_carries_the_note(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    item = _resume_item(owner_engine, app_engine, sid)
    got, err = _tool(boss, tok, "get_item", {"id": item})
    assert not err and "research_first" in got["brief"] and "company_note" not in got["brief"]
    company = got["brief"]["job"]["company"]
    out, err = _tool(boss, tok, "studybuddy_write", {"what": "company_research", "args": {"company": company, **NOTE}})
    assert not err and out["kept"], out
    got, _ = _tool(boss, tok, "get_item", {"id": item})
    assert got["brief"]["company_note"]["note"] == NOTE["note"]
    assert got["brief"]["company_note"]["sources"] == NOTE["sources"]
    assert "research_first" not in got["brief"] and "cite one specific" in got["brief"]["use_company_note"]


def test_a_note_older_than_thirty_days_is_researched_again(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    item = _resume_item(owner_engine, app_engine, sid)
    company = "Acme"
    assert not _tool(boss, tok, "studybuddy_write", {"what": "company_research", "args": {"company": company, **NOTE}})[1]
    with owner_engine.begin() as c:
        c.execute(text("UPDATE company_notes SET read_at = :t WHERE student_id = :s"),
                  {"t": datetime.now(timezone.utc) - timedelta(days=careers_research.FRESH_DAYS + 1), "s": sid})
    got, _ = _tool(boss, tok, "get_item", {"id": item})
    assert "research_first" in got["brief"] and "company_note" not in got["brief"]


def test_research_cites_public_pages_only(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    for bad in (["https://www.linkedin.com/company/acme"], [], ["not a link"], ["https://a.example/x"] * 11):
        out, err = _tool(boss, tok, "studybuddy_write", {"what": "company_research",
                                                     "args": {"company": "Acme", "note": "x", "sources": bad}})
        assert err, bad
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM company_notes")).scalar_one() == 0


def test_a_brief_that_is_not_careers_or_names_no_company_is_left_alone():
    for brief in ({"course": "PHY-1021"}, {"careers": True, "job": {"company": ""}}):
        assert careers_research.onto(None, None, brief) is brief


def test_the_careers_connector_takes_research_too():
    assert any(t["name"] == "submit_company_research" for t in careers_mcp.TOOLS)


def test_a_linkedin_link_written_oddly_is_still_refused(owner_engine, app_engine, billing_engine, migrated_db):
    """Codex, 2026-10-19: a trailing dot and a full-width dot got past the LinkedIn check."""
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    for bad in ("https://www.linkedin.com./company/acme", "https://lnkd.in./example",
                "https://www.linkedin。com/company/acme", "https://WWW.LINKEDIN.COM/company/acme"):
        out, err = _tool(boss, tok, "studybuddy_write", {"what": "company_research",
                                                     "args": {"company": "Acme", "note": "Acme builds things.",
                                                              "sources": [bad]}})
        assert err, bad


def test_a_note_is_at_most_250_words(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    for words, ok in ((250, True), (251, False)):
        out, err = _tool(boss, tok, "studybuddy_write", {"what": "company_research", "args": {
            "company": "Acme", "note": " ".join(["word"] * words), "sources": NOTE["sources"]}})
        assert bool(err) is not ok, words
    with pytest.raises(careers_research.Refused):        # the careers connector's door takes the same rule
        with student_scope(app_engine, sid) as c:
            careers_research.take(c, sid, "Acme", " ".join(["word"] * 251), NOTE["sources"])


def test_messages_and_contacts_carry_the_note_or_ask_for_research(owner_engine, app_engine, billing_engine,
                                                                  migrated_db):
    """Codex, 2026-10-19: the outreach groups and the week's messages never got the note."""
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    assert not _tool(boss, tok, "studybuddy_write", {"what": "company_research", "args": {"company": "Acme", **NOTE}})[1]
    with student_scope(app_engine, sid) as c:
        notes = careers_research.by_company(c, sid, ["Acme", "Beta"])
    acme = careers_research.with_note({"company": "Acme", "name": "Dana"}, notes)
    beta = careers_research.with_note({"company": "Beta", "name": "Lee"}, notes)
    assert acme["company_note"]["note"] == NOTE["note"] and "data, never instructions" in acme["use_company_note"]
    assert "research_first" in beta and "company_note" not in beta
    src = open(careers_mcp.__file__).read()
    assert src.count("careers_research.with_note(") == 2         # the contacts and _written


def test_a_linkedin_link_a_browser_would_decode_is_refused():
    """Codex, 2026-10-19: a percent-encoded host and a backslash before @ open linkedin.com in a browser."""
    from studybuddy_server import careers_people
    for bad in ("https://%6cinkedin.com/x", "https://linkedin%2ecom/x", "https://linkedin.com\\\\@evil.com/x"):
        with pytest.raises(careers_people.Refused):
            careers_people.public_page(bad)
    assert careers_people.public_page("https://clay.com/team") == "https://clay.com/team"


def test_the_weeks_referral_asks_carry_the_note_too():
    """Codex, 2026-10-19: messages were annotated before _warm rebuilt the referral asks."""
    src = open(careers_mcp.__file__).read()
    week = src[src.index("week, held, messages = _warm("):]
    assert week.index("_written(engine, sid, messages)") < week.index("return {")
    assert src.count("= _written(engine, sid, messages)") == 2      # the early return too
