"""A student may let their own agent look people up on LinkedIn (decision 2026-11-10): read only, in the student's own
signed-in browser, off until the student turns it on. Postings, forms and company research stay off LinkedIn."""
from sqlalchemy import text

from studybuddy_server import careers_mcp, legal
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _people_student
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)

PROFILE = "https://www.linkedin.com/in/ana-lee"


def _ana(source=PROFILE):
    return {"name": "Ana Lee", "title": "University Recruiter", "source_url": source, "why": "Recruits interns"}


def test_it_is_off_until_the_student_turns_it_on(client, app_engine):
    token, sid = _people_student(client, app_engine)
    who, _ = _call(client, token, "careers_whoami")
    assert "linkedin_search" not in who
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [_ana()]})
    assert err and "LinkedIn" in got
    got, err = _call(client, token, "careers_setup", {"plan": {"linkedin_search": "yes"}})
    assert err                                                                   # a true, never a word
    _call(client, token, "careers_setup", {"plan": {"linkedin_search": True}})
    who, _ = _call(client, token, "careers_whoami")
    rule = who["linkedin_search"].lower()
    for words in ("signed-in browser", "read only", "never connect", "never message", "never sign in",
                  "never ask for a password", "at most 3 searches", "submit_people"):
        assert words in rule, words


def test_a_person_found_on_linkedin_is_kept_with_their_profile_as_the_source(client, app_engine):
    token, sid = _people_student(client, app_engine)
    _call(client, token, "careers_setup", {"plan": {"linkedin_search": True}})
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [_ana(PROFILE + "/?trk=x")]})
    assert not err, got
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT source_url, linkedin_url FROM people WHERE student_id = :s"), {"s": sid}).one()
    assert row == (PROFILE, PROFILE)
    # Only a person's profile: a search page, a company page or a short link is still refused.
    for bad in ("https://www.linkedin.com/search/results/people/?keywords=clay", "https://www.linkedin.com/company/clay",
                "https://lnkd.in/x"):
        got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [_ana(bad)]})
        assert err and "source_url" in got, (bad, got)
    # Turned off again, it is refused again.
    _call(client, token, "careers_setup", {"plan": {"linkedin_search": False}})
    got, err = _call(client, token, "submit_people", {"company": "Clay", "people": [_ana()]})
    assert err


def test_the_rules_say_linkedin_only_as_whoami_allows_and_never_for_postings():
    assert "unless careers_whoami gives linkedin_search" in careers_mcp.RULES
    tool = next(t for t in careers_mcp.TOOLS if t["name"] == "submit_people")
    assert "linkedin_search" in tool["description"]
    research = next(t for t in careers_mcp.TOOLS if t["name"] == "submit_company_research")
    assert "never linkedin.com" in research["description"]
    plan = next(t for t in careers_mcp.TOOLS if t["name"] == "careers_setup")["inputSchema"]["properties"]["plan"]
    assert "only when the student asks" in plan["properties"]["linkedin_search"]["description"]


def test_the_terms_put_linkedin_on_the_student():
    page = " ".join(legal.terms_html().split())
    assert "LinkedIn" in page and "StudyBuddy is not responsible if LinkedIn restricts" in page


def test_a_profile_link_that_decodes_to_dots_is_never_a_profile():
    import pytest
    from studybuddy_server import careers_people
    for bad in ("https://www.linkedin.com/in/%2e%2e", "https://www.linkedin.com/in/%2E%2E/", "https://www.linkedin.com/in/a%2fb"):
        with pytest.raises(careers_people.Refused):
            careers_people.linkedin_profile(bad)
    assert careers_people.linkedin_profile("https://www.linkedin.com/in/jos%C3%A9-p") == "https://www.linkedin.com/in/jos%C3%A9-p"


def test_turned_off_a_person_found_on_linkedin_is_re_checked_off_linkedin(client, app_engine):
    from studybuddy_server import careers_people
    token, sid = _people_student(client, app_engine)
    _call(client, token, "careers_setup", {"plan": {"linkedin_search": True}})
    got, _ = _call(client, token, "submit_people", {"company": "Clay", "people": [_ana()]})
    (ref,) = got["refs"]
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE people SET verified_at = now() - interval '60 days' WHERE person_key = :k"), {"k": ref})
        (on,) = careers_people.annotate(c, sid, [{"ref": ref}])
    assert on["verify_person"] == careers_people.VERIFY_RULE                     # on: their page may be reopened
    _call(client, token, "careers_setup", {"plan": {"linkedin_search": False}})
    with student_scope(app_engine, sid) as c:
        (off,) = careers_people.annotate(c, sid, [{"ref": ref}])
    assert off["verify_person"] == careers_people.LINKEDIN_OFF_VERIFY_RULE and "never open" in off["verify_person"]
