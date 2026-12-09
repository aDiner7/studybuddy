"""Careers: which of a posting's words Jev is asked about, and the gate on where the student lives (decision
2026-10-16, which supersedes the term rules of 2026-10-15). The postings are the three whose live briefs, on
2026-10-16, listed heading words, sentence words and time zones as missing skills, and whose residency rule
Jev passed for a student in New York; their text is as StudyBuddy's Greenhouse reader gave it that day."""
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from studybuddy_server import careers, jev, scorer
from studybuddy_server.db import student_scope
from tests.server.test_careers import PROFILE, _admin
from tests.server.test_careers_jev import KEY, NO_WAIT
from tests.server.test_careers_jev_cut import OPEN, Route
from tests.server.test_careers_pack import _items, _ready
from tests.server.test_careers_resume import RESUME

HERE = Path(__file__).parent / "postings"
GP_AI = (HERE / "guidepoint_ai_data_science_intern.txt").read_text()
GP_APPSEC = (HERE / "guidepoint_appsec_intern.txt").read_text()
WURL = (HERE / "wurl_data_science_intern.txt").read_text()

# What the live briefs listed as missing that no honest draft should be refused for.
GENERIC = {"Proficiency", "APIs", "Qualifications", "Exposure", "Strong", "Eastern", "Central", "Remote", "PhD",
           "MSc", "BSc", "DataScience", "ML", "Physics", "Graph", "Large-scale",
           # and what a short bullet opens with ("Rapid learner"), which a short item's first word now reaches
           "High", "Rapid", "Independent", "Comfortable"}


@pytest.mark.parametrize("posting, real", [(GP_AI, {"LLM"}), (GP_APPSEC, {"DAST", "IAST", "SAST", "JavaScript"}),
                                           (WURL, {"Snowflake", "Databricks", "SQL"})],
                         ids=["guidepoint-ai", "guidepoint-appsec", "wurl"])
def test_the_terms_are_skills_and_never_headings_sentence_words_degrees_or_places(posting, real):
    terms = careers.posting_terms(posting)
    assert not GENERIC & set(terms), GENERIC & set(terms)
    assert real <= set(terms), real - set(terms)
    assert len(terms) < careers.TERMS_ASKED                 # nothing cut off by the cap


@pytest.mark.parametrize("posting, real", [(GP_AI, {"LLM"}), (GP_APPSEC, {"DAST", "IAST"}), (WURL, {"Snowflake"})],
                         ids=["guidepoint-ai", "guidepoint-appsec", "wurl"])
def test_even_if_jev_said_yes_to_every_term_no_generic_word_is_missing(posting, real):
    """The worst case: Jev takes every candidate but the employer's own names."""
    asks = [t for t in careers.posting_terms(posting) if t not in {"GPSU", "GuidePoint", "NE", "AppSec", "DevSecOps", "AI"}]
    missing = careers.posting_missing(asks, RESUME, [])
    assert not GENERIC & set(missing) and real <= set(missing), missing


def test_a_stored_cut_and_a_staged_brief_lose_their_generic_words_without_being_read_again():
    """Cuts read before the fix keep their asks; the same rule drops the generic ones where they are used."""
    stored = ["Proficiency", "LLM", "APIs", "Strong", "Eastern", "Remote", "PhD", "Snowflake"]
    assert careers.posting_missing(stored, RESUME, []) == ["LLM", "APIs", "Snowflake"]   # an API may be asked for
    # An agent's cut lists phrases: only a single hyphened word is a describing word.
    assert careers.posting_missing(["real-time systems", "large-scale"], RESUME, []) == ["real-time systems"]


def test_check_facts_never_refuses_a_draft_for_a_generic_word_a_brief_still_lists(
        typesafe_terms, owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    with student_scope(app_engine, sid) as c:
        careers.check_facts(c, sid, None, ["Strong", "Remote"], "- built a strong model, working remote")
        with pytest.raises(careers.Unconfirmed) as got:
            careers.check_facts(c, sid, None, ["Strong", "Tableau"], "- built a strong Tableau dashboard")
    assert "Tableau" in got.value.names and "Strong" not in got.value.names


@pytest.fixture
def typesafe_terms(monkeypatch):
    route = Route(required=set())
    monkeypatch.setattr(scorer, "JEV", jev.Jev(KEY, post=route, sleep=NO_WAIT))
    return route


# ---- Where the student lives.

def test_the_residency_question_is_asked_and_the_exclusion_is_within_what_jev_reads():
    route = Route()
    p = scorer.Profile(field="Computer Science", places="New York", kinds=["internship"])
    got = jev.read_postings(jev.Jev(KEY, post=route, sleep=NO_WAIT), p, [GP_AI])
    assert got == [{**OPEN, "asks": []}]
    body = route.calls[0]
    assert "lives_ok" in body["questions"] and body["state"]["student"]["places"] == "New York"
    assert "not available for candidates living in" in GP_AI[:scorer.POSTING_SENT]


def test_a_posting_that_excludes_where_the_student_lives_is_hidden_when_sure_and_checked_when_not():
    v = lambda **over: scorer.verdict_posting({**OPEN, **over})       # noqa: E731
    assert v(lives_ok=0.05)[:2] == ("hide", "it is not open to applicants living where you live")
    assert v(lives_ok=0.4)[:2] == ("check", "it may not be open to applicants living where you live")
    assert v()[0] == "pass"
    # A cut stored before 2026-10-16 has no lives_ok, and reads as before.
    assert scorer.verdict_posting({k: x for k, x in OPEN.items() if k != "lives_ok"})[0] == "pass"
    assert scorer.PostingGate(**{k: x for k, x in OPEN.items() if k != "lives_ok"}).lives_ok == 1.0


def test_a_posting_closed_to_the_students_state_is_never_written_for(
        typesafe_terms, owner_engine, app_engine, billing_engine, migrated_db):
    typesafe_terms.gate = {**OPEN, "lives_ok": 0.03}
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    careers.paste(app_engine, sid, GP_APPSEC, "")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET score = CAST(:j AS jsonb), score_version = :v"),
                  {"j": json.dumps({"role": "internship", "role_confidence": 0.93, "in_field": 0.9, "place_ok": 0.95}),
                   "v": scorer.Profile(**PROFILE).version()})
    careers.stage_fit(app_engine, sid)
    assert careers.stage(app_engine, sid) == 0 and not _items(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT cut->>'lives_ok' FROM job_leads")).scalar() == "0.03"


@pytest.mark.parametrize("posting, terms", [
    ("Requirements:\n- Python experience required", ["Python"]),
    ("Requirements:\n- Excel and Python", ["Excel", "Python"]),
    ("Requirements:\n- Python Development", ["Python", "Development"]),
    ("Python experience required", ["Python"]),
    ("Requirements:\n- Experience with Python and a bachelor degree", ["Python"]),
    ("Requirements:\n- Bachelor's degree and experience with SQL and Tableau", ["SQL", "Tableau"]),
    ("Requirements:\n- Pursuing a degree in Computer Science, Statistics or Physics", []),
])
def test_a_short_requirement_keeps_its_first_word_and_a_degree_hides_only_its_own_clause(posting, terms):
    """Codex on PR 265: the opener and degree rules must not lose a skill a short item or another clause names."""
    assert careers.posting_terms(posting) == terms


def test_a_skill_asked_for_is_never_taken_for_a_generic_word():
    """Codex on PR 265: what is refused must not lose a real ask, on either cut's `missing`."""
    asks = ["API", "Modeling", "Research", "scikit-learn", "TensorFlow-lite", "Large-scale", "AI-assisted"]
    assert careers.posting_missing(asks, "", []) == ["API", "Modeling", "Research", "scikit-learn", "TensorFlow-lite"]


def test_check_facts_still_refuses_apis_the_resume_lacks(
        typesafe_terms, owner_engine, app_engine, billing_engine, migrated_db):
    boss = _admin(migrated_db, app_engine, billing_engine)
    sid, _ = _ready(boss, app_engine)
    with student_scope(app_engine, sid) as c:
        with pytest.raises(careers.Unconfirmed) as got:
            careers.check_facts(c, sid, None, ["APIs"], "- built rest apis for the club")
    assert got.value.names == ["APIs"]


@pytest.mark.parametrize("posting, terms", [
    ("Requirements:\n- Working independently", []),
    ("Requirements:\n- Hands-on Python", ["Python"]),
    ("Requirements:\n- Real-time systems in C++", ["C++"]),
    ("Requirements:\n- TensorFlow-lite", ["TensorFlow-lite"]),
    ("Requirements:\n- Experience with Single-Sign-On", ["Single-Sign-On"]),
    ("Requirements:\n- Experience with Single Sign-On", ["Single", "Sign-On"]),
    ("Requirements:\n- Hands on Python", ["Python"]),
    ("Requirements:\n- Hands\u2013on Python", ["Python"]),
    ("Requirements:\n- Real Time systems in Python", ["Python"]),
    ("Experience with AI on Snowflake is required.", ["AI", "Snowflake"]),
    ("Requirements:\n- Long time Python users", ["Python"]),                  # no Long-time
])
def test_an_everyday_word_or_a_hyphened_describing_word_is_never_a_skill(posting, terms):
    """Codex's second pass on PR 265."""
    assert careers.posting_terms(posting) == terms
    assert careers.posting_missing(["Working", "Hands-on", "Real-time", "Full-time", "TensorFlow-lite", "Single-Sign-On",
                                    "Test-driven", "Object-oriented", "Model-based", "Hands\u2013on"],
                                   "", []) == ["TensorFlow-lite", "Single-Sign-On", "Test-driven", "Object-oriented", "Model-based"]
