"""The knock-out screen (decision 2026-11-08, spec item 11): a job's form questions are screened
against the student's stored facts when they are registered and again wherever a pack is written
or handed over. A conflict blocks — no pack artefact is written, no pack handed over — only where
the question's words state the requirement, the fact is stored and unambiguous, and the two
clearly disagree; anything less is a flag on the pack, and a missing fact is never guessed.

The student here is the fill suite's Dana Levi: the search says graduating May 2028, and the
standing answers say authorised yes, sponsorship no, New York. Each test moves the stored facts or
the stored form, never the code.
"""
from __future__ import annotations

import json
from datetime import date

import pytest
from sqlalchemy import text

from studybuddy_server import careers_knockout
from studybuddy_server.db import student_scope
from tests.server.test_careers_fill import RESUME_MD, _job
from tests.server.test_careers_mcp import _call
from tests.server.test_careers_pack import FIT, _items
from tests.server.test_connector import _tool

pytestmark = pytest.mark.usefixtures("old_path")       # as test_careers_fill, whose jobs these are

DEADLINE = {"label": "This internship requires graduating by June 2027. Do you graduate by then?",
            "kind": "student", "options": ["Yes", "No"], "required": True}
NO_SPONSOR = {"label": "This position does not offer sponsorship. Will you require visa sponsorship to work in the US?",
              "kind": "student", "options": ["Yes", "No"], "required": True}
CITIZEN = {"label": "Are you a US citizen?", "kind": "student", "options": ["Yes", "No"], "required": True}
AUTHORISED = {"label": "Are you authorized to work in the US?", "kind": "standard",
              "key": "authorised_to_work_in_the_us", "required": True}
WHY = {"label": "Why this company?", "kind": "draft", "required": False}
BOSTON = {"label": "You must be located in Boston for this role. Are you?",
          "kind": "student", "options": ["Yes", "No"], "required": True}


def _form(app_engine, sid, key, questions) -> None:
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET form = CAST(:f AS jsonb) WHERE student_id = :s AND lead_key = :k"),
                  {"s": sid, "k": key,
                   "f": json.dumps({"read_at": "2026-11-08", "by": "their agent",
                                    "questions": questions, "said": {}})})


def _say(app_engine, sid, **kw) -> None:
    """Move one stored standing answer, the way the student's own edit would."""
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE preferences SET careers_answers = careers_answers || CAST(:j AS jsonb) "
                       "WHERE student_id = :s"), {"s": sid, "j": json.dumps(kw)})


def _kept(app_engine, sid, key):
    with student_scope(app_engine, sid) as c:
        return c.execute(text("SELECT knockout FROM job_leads WHERE student_id = :s AND lead_key = :k"),
                         {"s": sid, "k": key}).scalar()


def _get(boss, tok, key):
    return _tool(boss, tok, "get_application", {"lead": key})


# --- the screen itself, no database -------------------------------------------------------------

def test_the_screen_is_narrow_and_conservative():
    facts = careers_knockout.facts({"authorised": "yes", "sponsorship": "yes", "relocate": "no",
                                    "city": "New York", "state": "New York", "graduation": "May 2029"},
                                   {"graduating": "May 2029"})
    today = date(2026, 11, 8)
    # The month is part of the deadline: May 2027 meets "by June 2027", July 2027 does not.
    assert careers_knockout.screen([DEADLINE], careers_knockout.facts({"graduation": "May 2027"}, {}),
                                   today=today)["state"] == "clear"
    assert careers_knockout.screen([DEADLINE], careers_knockout.facts({"graduation": "July 2027"}, {}),
                                   today=today)["state"] == "blocked"
    # Year options with a catch-all pass; without one that covers the student they block.
    years = {"label": "What is your expected graduation year?", "kind": "student",
             "options": ["2026", "2027", "2028"], "required": True}
    assert careers_knockout.screen([years], facts, today=today)["state"] == "blocked"
    years = {**years, "options": ["2026", "2027", "2028", "2029+"]}
    assert careers_knockout.screen([years], facts, today=today)["state"] == "clear"
    # Citizenship cannot block: StudyBuddy holds no such fact, and none is read off authorisation.
    assert careers_knockout.screen([CITIZEN], facts, today=today)["state"] == "flagged"
    # Enrolment likewise: school is a form answer, not a stored enrolment fact.
    enrolled = {"label": "Are you currently enrolled at a university?", "kind": "student",
                "options": ["Yes", "No"], "required": True}
    assert careers_knockout.screen([enrolled], facts, today=today)["state"] == "flagged"
    # A bare relocation question never blocks on a "no"; a named place the student is not in does.
    relocate = {"label": "Are you willing to relocate?", "kind": "standard",
                "key": "willing_to_relocate", "required": True}
    assert careers_knockout.screen([relocate], facts, today=today)["state"] == "clear"
    assert careers_knockout.screen([BOSTON], facts, today=today)["state"] == "blocked"
    # A named place with no relocation answer recorded only flags: willingness is the missing fact.
    no_move = careers_knockout.facts({"city": "New York", "state": "New York"}, {})
    assert careers_knockout.screen([BOSTON], no_move, today=today)["state"] == "flagged"
    # An override covers the conflict it names, by the question's words: reword it and it stands again.
    blocked = careers_knockout.screen([DEADLINE], facts, today=today)
    assert blocked["state"] == "blocked"
    aside = careers_knockout.screen([DEADLINE], facts, [{"conflicts": blocked["conflicts"]}], today=today)
    assert aside["state"] == "clear" and len(aside["overridden"]) == 1
    reworded = {**DEADLINE, "label": "This internship requires graduating by June 2027. Confirm you graduate by then?"}
    assert careers_knockout.screen([reworded], facts,
                                   [{"conflicts": blocked["conflicts"]}], today=today)["state"] == "blocked"


def test_facts_are_read_from_the_stores_and_never_guessed():
    empty = careers_knockout.facts({}, {})
    assert empty["graduation"] is None and empty["authorised"] == "" and empty["sponsorship"] == ""
    # The two stores disagree on the year: there is no graduation fact, and a deadline only flags.
    disagree = careers_knockout.facts({"graduation": "May 2029"}, {"graduating": "June 2028"})
    assert disagree["graduation"] is None and disagree["graduation_disagrees"]
    assert careers_knockout.screen([DEADLINE], disagree, today=date(2026, 11, 8))["state"] == "flagged"
    # Agreement on the year, with the answers' month, is a fact.
    agree = careers_knockout.facts({"graduation": "May 2029"}, {"graduating": "2029"})
    assert agree["graduation"] == (2029, 5)


# --- registration --------------------------------------------------------------------------------

def test_questions_are_screened_as_they_are_registered(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _, err = _call(boss, tok, "submit_form", {"lead": key, "questions": [
        {"label": "Are you authorized to work in the US?", "type": "yes_no", "required": True}]})
    assert not err
    kept = _kept(app_engine, sid, key)
    assert kept["state"] == "clear" and kept["checked"]["categories"] == ["work_authorisation"]


def test_a_blocking_form_is_recorded_at_registration(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _say(app_engine, sid, sponsorship="yes")
    _, err = _call(boss, tok, "submit_form", {"lead": key, "questions": [
        {"label": NO_SPONSOR["label"], "type": "yes_no", "required": True}]})
    assert not err      # registering is not refused; the screen is, and it is on the job from now on
    assert _kept(app_engine, sid, key)["state"] == "blocked"
    out, err = _get(boss, tok, key)
    assert err and "rules the student out" in out and "does not sponsor" in out


# --- the gates -----------------------------------------------------------------------------------

def test_a_graduation_window_conflict_refuses_the_pack(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _form(app_engine, sid, key, [DEADLINE])
    out, err = _get(boss, tok, key)
    assert err and "rules the student out" in out
    assert "graduating by June 2027" in out and "May 2028" in out     # the requirement, and the fact it meets
    assert _kept(app_engine, sid, key)["state"] == "blocked"


def test_no_pack_artefact_is_written_while_blocked(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    _form(app_engine, sid, key, [DEADLINE])
    items = {i.kind: i for i in _items(app_engine, sid)}
    out, err = _tool(boss, tok, "submit_draft", {"id": str(items["tailored_resume"].id),
                                                 "kind": "doc", "content": RESUME_MD})
    assert err and "rules the student out" in out
    out, err = _tool(boss, tok, "submit_draft", {"id": str(items["application_answers"].id),
                                                 "kind": "doc", "content": "The answers."})
    assert err and "rules the student out" in out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar() == 0
        # The attempts are kept, not stamped failed: a deliberate refusal, as the retention slice set down.
        row = c.execute(text("SELECT kept_submit IS NOT NULL AS kept, submit_error FROM work_items WHERE id = :i"),
                        {"i": items["tailored_resume"].id}).one()
        assert row.kept and row.submit_error is None


def test_a_blocked_job_takes_no_fit(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    _form(app_engine, sid, key, [DEADLINE])
    with student_scope(app_engine, sid) as c:
        fid = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief) "
                             "VALUES (:s, 'job_fit', :k, 'A fit', CAST(:b AS jsonb)) RETURNING id"),
                        {"s": sid, "k": key, "b": json.dumps({"version": "agent/1"})}).scalar()
        cut_before = c.execute(text("SELECT cut FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar()
    out, err = _tool(boss, tok, "submit_job_fit", {"id": str(fid), **FIT})
    assert err and "rules the student out" in out
    with student_scope(app_engine, sid) as c:
        # The item is still open, and the cut the earlier fit left is untouched: this fit was not taken.
        assert c.execute(text("SELECT count(*) FROM work_items WHERE id = :i"), {"i": fid}).scalar() == 1
        assert c.execute(text("SELECT cut FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar() == cut_before


def test_questions_registered_after_the_pack_is_written_are_caught_at_hand_out(
        owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    got, err = _get(boss, tok, key)
    assert not err and "prescan" not in got          # no form read yet: nothing to screen
    _form(app_engine, sid, key, [DEADLINE])          # the form arrives after the pack was written
    out, err = _get(boss, tok, key)
    assert err and "rules the student out" in out    # and the hand-out is where it is caught


# --- flags: writing proceeds, the flag showing ----------------------------------------------------

def test_a_citizenship_question_flags_and_the_pack_still_goes_out(
        owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _form(app_engine, sid, key, [CITIZEN])
    got, err = _get(boss, tok, key)
    assert not err, got
    assert got["prescan"]["state"] == "flagged"
    eyes = got["needs_student_eyes"]
    assert eyes[0]["label"] == "Are you a US citizen?" and eyes[0]["category"] == "citizenship"
    assert "holds no citizenship or clearance fact" in eyes[0]["reason"]


def test_ambiguous_wording_flags_but_does_not_block(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _form(app_engine, sid, key, [{"label": "This programme is for the class of 2027. What is your graduation year?",
                                  "kind": "student", "options": ["2027", "2028", "2029"], "required": True}])
    got, err = _get(boss, tok, key)
    assert not err, got
    assert got["prescan"]["state"] == "flagged" and got["needs_student_eyes"][0]["category"] == "graduation"


def test_a_missing_fact_flags_and_is_never_guessed(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _say(app_engine, sid, authorised="")
    _form(app_engine, sid, key, [AUTHORISED])
    got, err = _get(boss, tok, key)
    assert not err, got                                    # flagged, not blocked on an invented fact
    assert got["prescan"]["state"] == "flagged"
    assert got["needs_student_eyes"][0]["category"] == "work_authorisation"


def test_a_flagged_job_is_written_with_the_flag_showing(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine, write=False)
    _form(app_engine, sid, key, [CITIZEN])
    items = {i.kind: i for i in _items(app_engine, sid)}
    out, err = _tool(boss, tok, "submit_draft", {"id": str(items["tailored_resume"].id),
                                                 "kind": "doc", "content": RESUME_MD})
    assert not err, out
    assert out["prescan"]["state"] == "flagged" and out["prescan"]["flags"][0]["category"] == "citizenship"


# --- clear, and the audit record ------------------------------------------------------------------

def test_a_clean_form_passes_with_the_audit_record(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _form(app_engine, sid, key, [AUTHORISED, WHY, {"label": "Tell us about a project.",
                                                   "kind": "draft", "required": False}])
    got, err = _get(boss, tok, key)
    assert not err, got
    scan = got["prescan"]
    assert scan["state"] == "clear" and scan["conflicts"] == [] and scan["flags"] == []
    assert scan["checked"] == {"questions": 3, "categories": ["work_authorisation"]}
    assert "needs_student_eyes" not in got
    assert _kept(app_engine, sid, key)["state"] == "clear"      # the record is kept on the job too


def test_a_non_screened_question_never_blocks(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _form(app_engine, sid, key, [WHY, {"label": "Tell us about yourself.", "kind": "draft", "required": False}])
    got, err = _get(boss, tok, key)
    assert not err, got
    assert got["prescan"]["state"] == "clear" and got["prescan"]["checked"]["categories"] == []


# --- the override ---------------------------------------------------------------------------------

def test_an_override_is_recorded_and_unblocks_that_job_only(
        owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    _say(app_engine, sid, sponsorship="yes")
    _form(app_engine, sid, key, [DEADLINE, NO_SPONSOR])
    out, err = _get(boss, tok, key)
    assert err and "graduating by June 2027" in out and "does not sponsor" in out
    # A q the screen does not stand on cannot be overridden: the closed set is StudyBuddy's own conflicts.
    out, err = _call(boss, tok, "careers_knockout_override", {"lead_key": key, "questions": [7]})
    assert err and "not one of this job's knock-out conflicts" in out
    # One of two: the other still blocks, and the refusal no longer names the overridden one.
    out, err = _call(boss, tok, "careers_knockout_override", {"lead_key": key, "questions": [0]})
    assert not err, out
    out, err = _get(boss, tok, key)
    assert err and "does not sponsor" in out and "graduating by June 2027" not in out
    # Both: the pack goes out, showing the overrides; the record on the job keeps what was overridden.
    out, err = _call(boss, tok, "careers_knockout_override", {"lead_key": key, "questions": [1]})
    assert not err, out
    got, err = _get(boss, tok, key)
    assert not err, got
    assert [o["q"] for o in got["prescan"]["overridden"]] == [0, 1]
    kept = _kept(app_engine, sid, key)
    assert [o["conflicts"][0]["category"] for o in kept["overrides"]] == ["graduation", "sponsorship"]
    assert kept["overrides"][0]["by"] == "student"
    # A new conflict on the same job is not covered by the old overrides. (The relocation answer is
    # set first: with it unrecorded, a named place the student is not in would only flag.)
    _say(app_engine, sid, relocate="no")
    _form(app_engine, sid, key, [DEADLINE, NO_SPONSOR, BOSTON])
    out, err = _get(boss, tok, key)
    assert err and "Boston" in out
