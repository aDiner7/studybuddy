"""StudyBuddy Careers uses the student's own Cosign, through their own agent (plan
00-inbox/2026-10-24-careers-uses-the-students-cosign-plan.md, K1): read only, this week's companies only, a job by
the employer's own link, a person by their own page first. StudyBuddy itself never calls Cosign."""
import pytest
from pydantic import ValidationError
from sqlalchemy import text

from studybuddy_server import careers_mcp, legal, tools
from studybuddy_server.db import student_scope
from tests.server.test_careers_mcp import _call, _found, _people_student
from tests.server.test_connector import client  # noqa: F401  (client is a fixture)


def test_the_agent_is_told_to_read_cosign_only_and_only_for_this_week():
    rules = careers_mcp.RULES
    for words in ("Cosign", "read only", "this week's", "never write to Cosign", "signal",
                  "employer's own posting link", "own public page", "never quote a cosign",
                  "name a private signal", "ask once a run"):
        assert words in rules, words


def test_the_playbook_offers_cosign_to_startup_students_in_claude_and_says_how_to_use_it():
    playbook = careers_mcp.PLAYBOOK.read_text()
    for words in ("Cosign", "https://api.cosign.co/mcp", "member:read", "startups", "in Claude",
                  "invitation", "employer's own posting", "Offer it once", "do not ask again",
                  "only on that one ask and this week's companies", "Never name or hint at a private signal"):
        assert words in playbook, words


def test_the_privacy_wording_names_the_students_own_cosign():
    assert "your own Cosign" in legal.privacy_html()


def test_a_person_found_through_cosign_may_cite_their_cosign_profile(client, app_engine):
    # Plan D4: the person's own page is preferred, a cosign.co profile is the fallback. Pinned so a later change to
    # what counts as a public page cannot drop it silently.
    token, sid = _people_student(client, app_engine)
    _found(client, token, {"name": "Ana Lee", "title": "Founder", "source_url": "https://cosign.co/ana-lee",
                           "why": "Founded Clay's data team"})
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT source_url FROM people WHERE name = 'Ana Lee'")).scalar_one() == \
            "https://cosign.co/ana-lee"
    got, _ = _call(client, token, "careers_read", {"what": "contacts"})
    assert "Ana Lee" in [p["name"] for g in got["companies"] for p in g["contacts"]]


def test_a_job_lead_has_no_source_for_the_agent_to_name():
    # Plan D3: a Cosign find comes in by the employer's link as any lead does; this slice adds no source value.
    with pytest.raises(ValidationError):
        tools.JobLead(title="SWE Intern", company="Clay", link="https://jobs.ashbyhq.com/clay/1",
                      received="2026-10-24T12:00:00Z", source="cosign")
