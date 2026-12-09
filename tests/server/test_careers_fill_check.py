"""Careers: StudyBuddy checks what the agent says a form now shows (decision 2026-11-03, the student's agent uses its own
hands where it has them, and StudyBuddy checks the result). The agent reads each known question back after filling and
sends `values` with the fingerprint of the pack it filled from; StudyBuddy compares them with that pack's answers and
answers with a code per question. It checks the agent's report, not the form, and keeps no value anywhere."""
import json
import logging

import pytest
from sqlalchemy import text

from studybuddy_server import answers
from studybuddy_server.db import student_scope
from tests.server.test_careers_fill import _job
from tests.server.test_connector import _tool

# A form read ahead: two standard answers, a standard choice, the student's own choice, and two StudyBuddy cannot check.
FORM = {"read_at": "2026-11-03T02:00:00+00:00", "said": {"3": "She/her"}, "questions": [
    {"label": "Phone", "required": True, "kind": "standard", "key": "phone"},
    {"label": "City", "required": True, "kind": "standard", "key": "city"},
    {"label": "Are you authorized to work in the US?", "required": True, "kind": "standard",
     "key": "authorised_to_work_in_the_us"},
    {"label": "Pronouns", "required": False, "kind": "student", "options": ["She/her", "He/him"]},
    {"label": "Resume", "required": True, "kind": "resume"},
    {"label": "Why us?", "required": False, "kind": "draft"}]}
RIGHT = [{"q": 0, "kind": "text", "value": "212-555-0142"}, {"q": 1, "kind": "text", "value": "  new york "},
         {"q": 2, "kind": "choice", "value": "Yes"}, {"q": 3, "kind": "choice", "value": "She/her"}]
pytestmark = pytest.mark.usefixtures("old_path")       # as test_careers_fill, whose jobs these are
SECRET = "Zanzibar-7731"                     # a wrong city no store, log or answer may ever hold


def _formed(migrated_db, app_engine, billing_engine):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE lead_key = :k"), {"f": json.dumps(FORM), "k": key})
    got, err = _tool(boss, tok, "get_application", {"lead": key})
    assert not err, got
    return boss, sid, tok, key, got["fingerprint"]


def _fill(app_engine, sid):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT fill FROM job_leads")).scalar_one()


def _report(boss, tok, key, fp, values, **more):
    return _tool(boss, tok, "report_fill", {"lead": key, "filled": [], "resume_attached": True, "fingerprint": fp,
                                            "values": values, "path": "own", **more})


def test_a_full_match_ends_the_check_and_keeps_no_value(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _report(boss, tok, key, fp, RIGHT)
    assert not err, out
    check = out["check"]
    assert check["state"] == "match" and check["codes"] == {"0": "matches", "1": "matches", "2": "matches", "3": "matches"}
    assert check["unchecked"] == ["Resume", "Why us?"]
    kept = _fill(app_engine, sid)
    assert kept["check"]["state"] == "match" and kept["path"] == "own"
    # The kept names are StudyBuddy's own labels for the questions reported filled, never the agent's text.
    assert kept["filled"] == ["Phone", "City", "Are you authorized to work in the US?", "Pronouns"]
    assert kept["left"] == ["Resume", "Why us?"]
    assert "values" not in kept and "212-555-0142" not in json.dumps(kept) and "new york" not in json.dumps(kept)
    part = boss.get("/careers").text
    assert "Reported answers match" in part and "form verified" not in part


def test_a_differing_answer_asks_for_a_fix_and_three_misses_need_the_student(owner_engine, app_engine, billing_engine,
                                                                            migrated_db, caplog):
    caplog.set_level(logging.DEBUG)
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    wrong = [*RIGHT[:1], {"q": 1, "kind": "text", "value": SECRET}, *RIGHT[2:]]
    out, err = _report(boss, tok, key, fp, wrong)
    assert not err and out["check"]["state"] == "retry" and out["check"]["codes"]["1"] == "differs"
    assert "City" in out["check"]["next"] and "read" in out["check"]["next"]
    # The same report again, in another order, is the same attempt.
    out, _ = _report(boss, tok, key, fp, list(reversed(wrong)))
    assert out["check"]["state"] == "retry" and _fill(app_engine, sid)["check"]["attempts"] == 1
    out, _ = _report(boss, tok, key, fp, [*wrong[:3], {"q": 3, "kind": "choice", "value": "He/him"}])
    assert out["check"]["state"] == "retry"
    out, _ = _report(boss, tok, key, fp, [*RIGHT[:1], {"q": 1, "kind": "text", "value": ""}, *RIGHT[2:]])
    assert out["check"]["state"] == "needs_review" and out["check"]["codes"]["1"] == "empty"
    assert "stop" in out["check"]["next"].lower() and "student" in out["check"]["next"]
    # A match after review is needed does not clear it: the student reads it. Nor does a report with no values.
    out, _ = _report(boss, tok, key, fp, RIGHT)
    assert out["check"]["state"] == "needs_review"
    out, _ = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["City"], "resume_attached": True})
    assert out["check"]["state"] == "needs_review" and _fill(app_engine, sid)["check"]["state"] == "needs_review"
    part = boss.get("/careers").text
    assert "Needs your review" in part and "City" in part
    # The wrong value was never kept, logged, or said back.
    with student_scope(app_engine, sid) as c:
        rows = json.dumps([list(r) for r in c.execute(text("SELECT * FROM agent_calls")).all()], default=str)
        lead = json.dumps([list(r) for r in c.execute(text("SELECT * FROM job_leads")).all()], default=str)
    assert SECRET not in rows and SECRET not in lead and SECRET not in caplog.text and SECRET not in part


def test_an_unreadable_or_unreported_question_needs_the_student_at_once(owner_engine, app_engine, billing_engine,
                                                                       migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _report(boss, tok, key, fp, [*RIGHT[:3], {"q": 3, "kind": "unreadable"}])
    assert not err and out["check"]["state"] == "needs_review" and out["check"]["codes"]["3"] == "unreadable"
    boss2, sid2, tok2, key2, fp2 = _formed(migrated_db, app_engine, billing_engine)
    out, _ = _report(boss2, tok2, key2, fp2, RIGHT[:3])
    assert out["check"]["state"] == "needs_review" and out["check"]["codes"]["3"] == "not_reported"


def test_an_unknown_or_superseded_fingerprint_is_never_a_match(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _report(boss, tok, key, "0" * 64, RIGHT)
    assert not err and out["check"]["state"] == "needs_review" and out["check"]["codes"] == {}
    # The student changes an answer: the pack the agent filled from is no longer the job's.
    from tests.server.test_connector import _csrf
    boss.post("/careers/answers", data={"csrf": _csrf(boss), "phone": "212 555 0199", "city": "Boston"})
    out, _ = _report(boss, tok, key, fp, RIGHT)
    assert out["check"]["state"] == "needs_review" and "changed" in out["check"]["next"]


def test_a_report_without_values_or_known_questions_is_unchecked(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)       # no form read ahead
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Phone"], "resume_attached": True})
    assert not err and out["check"]["state"] == "unchecked" and "values" in out["check"]["next"]
    fp = _tool(boss, tok, "get_application", {"lead": key})[0]["fingerprint"]
    # With no known questions there is no question 0: a value is refused, never taken unchecked (Codex, 2026-11-03).
    out, err = _report(boss, tok, key, fp, [{"q": 0, "kind": "text", "value": "x"}])
    assert err and "question this pack does not have" in json.dumps(out)
    assert _fill(app_engine, sid)["check"]["state"] == "unchecked"
    assert "Not checked" in boss.get("/careers").text


def test_a_malformed_report_says_where_and_never_what(owner_engine, app_engine, billing_engine, migrated_db, caplog):
    caplog.set_level(logging.DEBUG)
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    for bad in ([{"q": 1, "kind": "checked", "value": SECRET}], [{"q": 1, "kind": "text", "value": SECRET * 40}],
                [{"q": 1, "kind": "text", "value": SECRET, "note": SECRET}], [{"q": 999, "kind": "text", "value": SECRET}]):
        out, err = _report(boss, tok, key, fp, bad)
        assert err and SECRET not in json.dumps(out), out
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": [], "values": RIGHT})    # values need the pack
    assert err and "fingerprint" in json.dumps(out)
    with student_scope(app_engine, sid) as c:
        rows = json.dumps([list(r) for r in c.execute(text("SELECT * FROM agent_calls")).all()], default=str)
    assert SECRET not in rows and SECRET not in caplog.text


def test_the_rules_hand_the_agent_its_own_tools_and_the_hard_stops():
    for said in ("your own browser or computer-use tools", "how to stop", "Pay", "Purchase", "Place order", "Sign",
                 "values", "fingerprint"):
        assert said in answers.RULES, said


# Codex code review, 2026-11-03 (pass A).
def test_a_values_report_never_keeps_the_agents_names_even_on_a_bad_fingerprint(owner_engine, app_engine,
                                                                                billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": [SECRET], "left": [SECRET], "stopped": "done",
                                                "fingerprint": "0" * 64, "values": RIGHT})
    assert not err and out["check"]["state"] == "needs_review"
    kept = _fill(app_engine, sid)
    assert SECRET not in json.dumps(kept) and kept["filled"] == [] and kept["left"] == []


def test_a_tick_matches_only_a_yes_or_no_answer():
    assert answers._same("authorised_to_work_in_the_us", "yes", {"kind": "checked", "value": True})
    assert answers._same("authorised_to_work_in_the_us", "no", {"kind": "checked", "value": False})
    for want in ("New York", "Prefer not to say", "+1 (212) 555-0142"):
        assert not answers._same("city", want, {"kind": "checked", "value": False}), want
        assert not answers._same("city", want, {"kind": "checked", "value": True}), want


def test_a_phone_is_its_whole_number_and_a_link_keeps_its_paths_case():
    us = "+1 (212) 555-0142"
    assert answers._same("phone", us, {"kind": "text", "value": "212.555.0142"})
    assert answers._same("phone", us, {"kind": "text", "value": "1 212 555 0142"})
    assert not answers._same("phone", us, {"kind": "text", "value": "+44 212 555 0142"})
    assert not answers._same("phone", us, {"kind": "text", "value": "212 555 0142 ext 9"})
    site = "https://example.com/Ariel"
    assert answers._same("website", site, {"kind": "text", "value": "http://www.Example.com/Ariel/"})
    assert answers._same("website", site, {"kind": "text", "value": "www.example.com/Ariel"})
    assert not answers._same("website", site, {"kind": "text", "value": "https://example.com/ariel"})
    # A port or a fragment is another place; a link that cannot be read is no match and raises nothing (pass B).
    assert not answers._same("website", site, {"kind": "text", "value": "https://example.com:8443/Ariel"})
    assert not answers._same("website", site, {"kind": "text", "value": "https://example.com/Ariel#other"})
    assert not answers._same("website", site, {"kind": "text", "value": "https://exa\uff0fmple.com:x/Ariel"})
    assert not answers._same("website", site, {"kind": "text", "value": "http://[::1"})
    assert not answers._same("website", site, {"kind": "text", "value": "https://example.com:0/Ariel"})        # pass C
    assert not answers._same("website", "https://[::1]:80/Ariel", {"kind": "text", "value": "https://[::1:80]/Ariel"})
    assert not answers._same("website", "https:///Ariel", {"kind": "text", "value": "https:///Ariel"})     # pass D
    assert not answers._same("website", site, {"kind": "text"}) and not answers._same("city", "NY", {"kind": "choice"})


def test_a_names_only_report_keeps_the_count(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    for city in ("Boston", "Chicago"):
        out, _ = _report(boss, tok, key, fp, [*RIGHT[:1], {"q": 1, "kind": "text", "value": city}, *RIGHT[2:]])
        assert out["check"]["state"] == "retry"
    out, _ = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["City"], "resume_attached": True})
    assert out["check"]["state"] == "unchecked" and _fill(app_engine, sid)["check"]["attempts"] == 2
    out, _ = _report(boss, tok, key, fp, [*RIGHT[:1], {"q": 1, "kind": "text", "value": "Denver"}, *RIGHT[2:]])
    assert out["check"]["state"] == "needs_review"


def test_one_question_once_and_only_the_packs(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _report(boss, tok, key, fp, [*RIGHT, {"q": 1, "kind": "text", "value": "Boston"}])
    assert err and "once" in json.dumps(out)
    out, err = _report(boss, tok, key, fp, [*RIGHT, {"q": 40, "kind": "text", "value": "x"}])
    assert err and "question this pack does not have" in json.dumps(out)


def test_an_answers_key_in_a_malformed_value_is_never_echoed(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _report(boss, tok, key, fp, [{"q": 1, "kind": "text", "value": "x", SECRET: True}])
    assert err and SECRET not in json.dumps(out)
    with student_scope(app_engine, sid) as c:
        rows = json.dumps([list(r) for r in c.execute(text("SELECT * FROM agent_calls")).all()], default=str)
    assert SECRET not in rows


def test_the_rules_keep_the_agent_off_assessments():
    assert "quiz, test or exam" in answers.RULES and "Esc" in answers.RULES


def test_an_unticked_box_that_answers_no_is_filled(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    form = {**FORM, "questions": [{"label": "Do you need sponsorship?", "required": True, "kind": "standard",
                                   "key": "needs_visa_sponsorship"}]}
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE lead_key = :k"), {"f": json.dumps(form), "k": key})
    fp = _tool(boss, tok, "get_application", {"lead": key})[0]["fingerprint"]
    out, err = _report(boss, tok, key, fp, [{"q": 0, "kind": "checked", "value": False}])
    assert not err and out["check"]["state"] == "match"
    kept = _fill(app_engine, sid)
    assert kept["filled"] == ["Do you need sponsorship?"] and kept["left"] == []
