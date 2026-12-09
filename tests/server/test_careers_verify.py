"""Careers verifies the artefact and the fill (decision 2026-11-08, spec item 7 of the manual test of
2026-11-08). The pack's resume is a file StudyBuddy renders and serves; it is checked from its own bytes —
a real PDF, a resume's pages, the pack's words — before the pack is handed over, and a report_fill
naming any other file is refused. The read-back of 2026-11-03 gains a structured mismatch list and a
verified verdict the week's filled test reads. A written pack states its version, keeps its earlier
versions, and is kept past the newest-200 listing window, with the cut itself counted."""
import hashlib
import uuid
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from studybuddy_server import answers, careers_mcp, careers_verify, documents
from studybuddy_server.db import student_scope
from tests.server.test_careers_fill import RESUME_MD, _job
from tests.server.test_careers_fill_check import RIGHT, _fill, _formed, _report
from tests.server.test_careers_pack import _items
from tests.server.test_connector import _tool

pytestmark = pytest.mark.usefixtures("old_path")       # as test_careers_fill, whose jobs these are
HTML = b"<!doctype html><html><head><title>StudyBuddy</title></head><body>Sign in</body></html>"


def _other_pdf() -> bytes:
    return documents.pdf_bytes(documents.Doc(
        "Resume", "Priya Nair\npriya@example.edu\n\n## Experience\n**Globex — Designer**, 2025\n"
                  "- Drew wireframes for a banking app used by forty thousand people in three countries\n"))


# --- the artefact check itself ---------------------------------------------------------------

def test_check_pdf_refuses_html_and_another_jobs_resume():
    ok, why, _ = careers_verify.check_pdf(HTML, RESUME_MD)
    assert not ok and "not a PDF" in why
    ok, why, _ = careers_verify.check_pdf(_other_pdf(), RESUME_MD)
    assert not ok and "not the pack's resume" in why
    data = documents.pdf_bytes(documents.Doc("Tailored resume", RESUME_MD))
    ok, why, pages = careers_verify.check_pdf(data, RESUME_MD)
    assert ok and pages >= 1, why


def test_the_pack_names_its_file_and_its_versions(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    got, err = _tool(boss, tok, "get_application", {"lead": key})
    assert not err, got
    _, data, media = documents.build(app_engine, sid, uuid.UUID(got["resume"]["id"]), "pdf")
    assert media == "application/pdf"
    assert got["resume"]["file"] == {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                                     "pages": careers_verify.artefact(app_engine, sid,
                                                                      uuid.UUID(got["resume"]["id"]))["pages"]}
    assert got["resume"]["file"]["pages"] >= 1
    assert got["resume"]["version"] == 1 and got["answers_version"] == 1


def test_a_pack_whose_own_file_does_not_check_out_is_not_handed_over(owner_engine, app_engine,
                                                                     billing_engine, migrated_db):
    # The resume's file cannot be built at all (its words are a LaTeX draft that does not compile):
    # the pack is refused, not handed over with an unchecked file.
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET kind = 'tex', content = '\\\\documentclass{article}\\\\begin{document}\\\\broken{' "
                       "WHERE id = (SELECT s.id FROM submissions s JOIN work_items w ON w.id = s.item_id "
                       "WHERE w.kind = 'tailored_resume')"))
    out, err = _tool(boss, tok, "get_application", {"lead": key})
    assert err and "does not check out" in out


# --- report_fill and the named file ----------------------------------------------------------

def test_a_report_naming_another_file_is_refused_and_keeps_nothing(owner_engine, app_engine,
                                                                   billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    for data in (HTML, _other_pdf()):
        out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Resume"], "resume_attached": True,
                                                    "attachment": {"sha256": hashlib.sha256(data).hexdigest(),
                                                                   "bytes": len(data)}})
        assert err and "not the resume StudyBuddy holds" in out, out
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT fill FROM job_leads WHERE lead_key = :k"), {"k": key}).scalar_one() is None


def test_a_report_naming_the_packs_file_is_kept_as_verified(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    named = {"sha256": got["resume"]["file"]["sha256"], "bytes": got["resume"]["file"]["bytes"]}
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Resume"], "resume_attached": True,
                                                "attachment": named})
    assert not err and out["check"]["attachment"] == "verified" and out["check"]["verified"] is True
    kept = _fill(app_engine, sid)
    assert kept["attachment"] == {"sha256": got["resume"]["file"]["sha256"],
                                  "bytes": got["resume"]["file"]["bytes"], "verified": True}
    assert careers_mcp._filled(SimpleNamespace(fill=kept))


# --- the read-back verdict -------------------------------------------------------------------

def test_a_matching_read_back_with_the_file_verified_counts_as_filled(owner_engine, app_engine,
                                                                      billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    got, _ = _tool(boss, tok, "get_application", {"lead": key})
    named = {"sha256": got["resume"]["file"]["sha256"], "bytes": got["resume"]["file"]["bytes"]}
    out, err = _report(boss, tok, key, fp, RIGHT, attachment=named)
    assert not err and out["check"]["state"] == "match" and out["check"]["mismatches"] == []
    assert out["check"]["verified"] is True and out["check"]["attachment"] == "verified"
    assert careers_mcp._filled(SimpleNamespace(fill=_fill(app_engine, sid)))


def test_a_differing_read_back_is_not_a_fill_and_names_the_mismatch(owner_engine, app_engine,
                                                                    billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    wrong = [*RIGHT[:1], {"q": 1, "kind": "text", "value": "Boston"}, *RIGHT[2:]]
    out, err = _report(boss, tok, key, fp, wrong)
    assert not err and out["check"]["state"] == "retry" and out["check"]["verified"] is False
    assert out["check"]["mismatches"] == [{"q": 1, "label": "City", "code": "differs"}]
    assert not careers_mcp._filled(SimpleNamespace(fill=_fill(app_engine, sid)))


def test_a_claimed_attachment_with_no_file_named_is_not_a_fill(owner_engine, app_engine,
                                                               billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _report(boss, tok, key, fp, RIGHT)          # _report says resume_attached, names no file
    assert not err and out["check"]["state"] == "match"
    assert out["check"]["attachment"] == "unverified" and out["check"]["verified"] is False
    assert not careers_mcp._filled(SimpleNamespace(fill=_fill(app_engine, sid)))


def test_no_read_back_where_answers_are_held_is_not_a_fill(owner_engine, app_engine, billing_engine, migrated_db):
    boss, sid, tok, key, fp = _formed(migrated_db, app_engine, billing_engine)
    out, err = _tool(boss, tok, "report_fill", {"lead": key, "filled": ["Phone"], "resume_attached": False})
    assert not err and out["check"]["state"] == "unchecked" and out["check"]["verified"] is False
    assert out["check"]["attachment"] == "not_attached"
    assert not careers_mcp._filled(SimpleNamespace(fill=_fill(app_engine, sid)))


def test_a_blank_the_pack_intends_reads_back_blank_without_a_mismatch():
    got = {"fingerprint": "f" * 64, "standard": {"phone": "212 555 0142", "salary": ""},
           "questions": [{"label": "Phone", "required": True, "from": "standard.phone"},
                         {"label": "Salary", "required": False, "from": "standard.salary"}]}
    said = {"fingerprint": "f" * 64, "values": [{"q": 0, "kind": "text", "value": "212 555 0142"},
                                                {"q": 1, "kind": "text", "value": ""}]}
    _, answer, _ = answers._check(got, said, {})
    assert answer["state"] == "match" and answer["mismatches"] == [] and answer["unchecked"] == ["Salary"]


# --- versions ---------------------------------------------------------------------------------

def test_a_pack_edit_increments_its_version_and_keeps_the_first(owner_engine, app_engine,
                                                                billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    first, _ = _tool(boss, tok, "get_application", {"lead": key})
    items = {i.kind: str(i.id) for i in _items(app_engine, sid)}
    edited = RESUME_MD + "\n## Projects\n- Built a trading dashboard in Python over one summer\n"
    out, err = _tool(boss, tok, "submit_draft", {"id": items["tailored_resume"], "kind": "doc", "content": edited})
    assert not err, out
    got, _ = _tool(boss, tok, "get_application", {"lead": key, "history": True})
    assert got["resume"]["version"] == 2 and got["resume"]["text"] == edited
    past = got["history"]["tailored_resume"]
    assert [v["version"] for v in past] == [2, 1] and past[1]["id"] == first["resume"]["id"]
    # The first version is still StudyBuddy's file, at its own identity, and it is not the second's.
    one = careers_verify.artefact(app_engine, sid, uuid.UUID(past[1]["id"]))
    assert one["ok"] and one["sha256"] != got["resume"]["file"]["sha256"]


# --- the listing window -----------------------------------------------------------------------

def test_a_written_pack_survives_the_window_and_the_cut_is_counted(owner_engine, app_engine,
                                                                   billing_engine, migrated_db):
    boss, sid, tok, key = _job(migrated_db, app_engine, billing_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE job_leads SET received_at = now() - interval '40 days' WHERE lead_key = :k"),
                  {"k": key})
        newer = [{"k": f"li:{2000 + i}", "t": f"Role {i}", "co": f"Co{i}", "r": i} for i in range(205)]
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                       "VALUES (:s, :k, :t, :co, '', 'alert', now() - make_interval(mins => :r))"),
                  [{"s": sid, **r} for r in newer])
        older = [{"k": f"li:{3000 + i}", "t": f"Old {i}", "co": f"OldCo{i}"} for i in range(3)]
        c.execute(text("INSERT INTO job_leads (student_id, lead_key, title, company, place, source, received_at) "
                       "VALUES (:s, :k, :t, :co, '', 'alert', now() - interval '50 days')"),
                  [{"s": sid, **r} for r in older])
    entries, cut, total = [], None, None
    page = 1
    while True:
        out = careers_mcp._jobs(app_engine, sid, page)
        entries += out["jobs"]
        cut, total = out.get("cut"), out["total"]
        if page >= out["pages"]:
            break
        page += 1
    by_key = {e["lead_key"]: e for e in entries}
    assert total == len(entries) and cut == 8                      # 209 held, 201 loaded (200 + the kept pack)
    assert "kept past the newest 200" in by_key[key]["warning"]
    assert all(f"li:{3000 + i}" not in by_key for i in range(3))    # unwritten and past the window: cut, and counted
