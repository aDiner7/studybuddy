"""Revise (Ari, 2026-11-16): a student asked Muse to rewrite a mock exam and a study guide, and it handed back a
loose .md file, since no tool let it reach finished work. `finished` finds a done chapter or paper and its text;
`revise` keeps the rewrite as the item's next version, so StudyBuddy lays it out as it does every other version."""
import uuid

import pytest
from sqlalchemy import text

from studybuddy_server import mcp, tools
from studybuddy_server.db import student_scope
from tests.server.test_documents import _student, _submission


def tex(words: str) -> str:
    """A mock paper or key as one is handed in since 2026-11-17: a whole exam-class document."""
    return ("\\documentclass[11pt]{exam}\n\\begin{document}\n\\begin{questions}\n\\question " + words
            + "\n\\question Two.\n\\end{questions}\n\\end{document}\n")


@pytest.fixture(autouse=True)
def compiles(monkeypatch):
    """Revising a paper compiles it; the sandbox's answer is faked here (test_latex_mock compiles a real one)."""
    from studybuddy_server import documents
    from tests.server.latex_papers import _compiled
    monkeypatch.setattr(documents, "compile_paper", _compiled)


def _read(app_engine, sid, **args):
    return tools.call(app_engine, sid, "studybuddy_read", {"what": "finished", "args": args})


def _revise(app_engine, sid, **args):
    return tools.call(app_engine, sid, "studybuddy_write", {"what": "revise", "args": args})


def test_finished_lists_study_material_and_hands_back_the_newest_text(owner_engine, app_engine):
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# Chapter 2\n\nForce.", {"quiz": [{"question": "F?", "answer": "ma"}]})
    paper = _submission(app_engine, sid, "mock_exam", "# Midterm\n\n1. Define F.", {"answer_key": "1. ma"},
                        title="PHY-1021: Midterm mock", item_kind="mock_exam")
    _submission(app_engine, sid, "doc", "# Resume\n\nMine.", title="Resume", item_kind="tailored_resume")
    listed = _read(app_engine, sid)["finished"]
    assert {r["id"] for r in listed} == {str(note), str(paper)}, "a resume is not school work"
    assert {r["kind"] for r in listed} == {"notes", "mock_exam"}
    one = _read(app_engine, sid, id=str(paper))
    assert one["markdown"] == "# Midterm\n\n1. Define F." and one["answer_key_markdown"] == "1. ma"
    assert _read(app_engine, sid, kind="notes")["finished"][0]["title"] == "PHY-1021: Chapter 2"


def test_revise_keeps_a_new_version_with_its_downloads(owner_engine, app_engine):
    sid = _student(owner_engine)
    paper = _submission(app_engine, sid, "mock_exam", "# Midterm\n\n1. Define F.", {"answer_key": "1. ma"},
                        title="PHY-1021: Midterm mock", item_kind="mock_exam")
    got = _revise(app_engine, sid, id=str(paper), base_version=1, markdown=tex("1. Define F.\n2. Define p."),
                  answer_key_markdown=tex("1. ma\n2. mv"))
    assert got["version"] == 2 and got["pdf"].endswith(f"/work/{got['id']}.pdf")
    assert "docx" not in got, "a LaTeX paper is a PDF (2026-11-17)"
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT content, meta FROM submissions WHERE id = :i"), {"i": got["id"]}).one()
    assert "Define p" in row.content and row.meta["answer_key"] == tex("1. ma\n2. mv") and row.meta["revised_by_agent"]
    # The newest is what `finished` hands back, whichever version's id the agent held.
    assert "Define p" in _read(app_engine, sid, id=str(paper))["markdown"]
    # The same words again are the same version.
    again = _revise(app_engine, sid, id=str(paper), base_version=2, markdown=tex("1. Define F.\n2. Define p."),
                    answer_key_markdown=tex("1. ma\n2. mv"))
    assert again["id"] == got["id"] and again["version"] == 2


def test_a_revised_note_keeps_its_quiz_and_its_key_when_none_is_given(owner_engine, app_engine):
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# Chapter 2\n\nForce.", {"quiz": [{"question": "F?", "answer": "ma"}]})
    got = _revise(app_engine, sid, id=str(note), base_version=1, markdown="# Chapter 2\n\nForce, clearer.")
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": got["id"]}).scalar_one()
    assert meta["quiz"] == [{"question": "F?", "answer": "ma"}]


@pytest.mark.parametrize("kind,item", [("doc", "homework"), ("doc", "tailored_resume")])
def test_revise_refuses_anything_but_study_material(owner_engine, app_engine, kind, item):
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, kind, "# Draft\n\nText.", item_kind=item)
    with pytest.raises(tools.ToolError, match="notes or a mock exam"):
        _revise(app_engine, sid, id=str(sub), base_version=1, markdown="# Draft\n\nBetter.")


def test_a_homework_draft_is_read_back_but_never_revised(owner_engine, app_engine):
    """Ari, 2026-11-30: asked for their FYWR draft in Claude, the agent could only say StudyBuddy would not show it,
    since `finished` refused homework as `revise` does. The student reads their own draft; changing it stays theirs."""
    sid = _student(owner_engine)
    essay = _submission(app_engine, sid, "doc", "# Essay\n\nMine.", title="FYWR-1020: Reflection",
                        item_kind="homework")
    _submission(app_engine, sid, "doc", "# Resume\n\nMine.", item_kind="tailored_resume")
    listed = _read(app_engine, sid)["finished"]
    assert [(r["id"], r["kind"]) for r in listed] == [(str(essay), "homework")], "resumes stay out"
    assert [r["id"] for r in _read(app_engine, sid, kind="homework")["finished"]] == [str(essay)]
    one = _read(app_engine, sid, id=str(essay))
    assert one["kind"] == "homework" and one["markdown"] == "# Essay\n\nMine." and one["version"] == 1
    assert one["answer_key_markdown"] is None and one["quiz"] is None
    with pytest.raises(tools.ToolError, match="notes or a mock exam can be revised. A homework draft is shown"):
        _revise(app_engine, sid, id=str(essay), base_version=1, markdown="# Essay\n\nTheirs now.")
    with pytest.raises(tools.ToolError, match="no such"):
        _read(app_engine, _student(owner_engine), id=str(essay))


def test_a_resume_is_not_read_through_finished(owner_engine, app_engine):
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "doc", "# Resume\n\nText.", item_kind="tailored_resume")
    with pytest.raises(tools.ToolError, match="notes, a mock exam or homework"):
        _read(app_engine, sid, id=str(sub))


def test_a_revised_paper_in_markdown_is_refused_as_a_submitted_one_is(owner_engine, app_engine):
    """Since 2026-11-17 a mock paper is LaTeX, revised or handed in."""
    sid = _student(owner_engine)
    paper = _submission(app_engine, sid, "mock_exam", tex("1. Q."), {"answer_key": tex("1. A")},
                        item_kind="mock_exam")
    with pytest.raises(tools.ToolError, match="paper is not a LaTeX document"):
        _revise(app_engine, sid, id=str(paper), base_version=1, markdown="# Midterm\n\n1. Solve x = 3.")


def test_another_students_work_is_not_there(owner_engine, app_engine):
    a, b = _student(owner_engine), _student(owner_engine)
    note = _submission(app_engine, a, "notes", "# Chapter 2\n\nForce.")
    for call in (lambda: _read(app_engine, b, id=str(note)),
                 lambda: _revise(app_engine, b, id=str(note), base_version=1, markdown="# Mine now")):
        with pytest.raises(tools.ToolError, match="no such"):
            call()
    with pytest.raises(tools.ToolError, match="no such"):
        _read(app_engine, a, id=str(uuid.uuid4()))


def test_every_agent_is_told_to_revise_rather_than_hand_back_a_file():
    for app in ("claude", "chatgpt", "muse"):
        told = mcp.instructions(False, app=app)
        assert 'studybuddy_write what "revise"' in told and "never a file of your own" in told, app
    assert {"finished", "revise"} <= {c["what"] for c in tools.can()}


def test_a_rewrite_of_an_older_version_is_refused_so_the_students_edit_stands(owner_engine, app_engine):
    """Codex pass 1, P1: the agent read version 1, the student saved version 2 on the site."""
    from studybuddy_server import documents
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# Chapter 2\n\nForce.")
    documents.save_edit(app_engine, sid, note, "# Chapter 2\n\nForce, in my words.")
    with pytest.raises(tools.ToolError, match="changed since"):
        _revise(app_engine, sid, id=str(note), base_version=1, markdown="# Chapter 2\n\nAgent's words.")
    assert "in my words" in _read(app_engine, sid, id=str(note))["markdown"]


def test_going_back_to_earlier_words_makes_them_the_newest(owner_engine, app_engine):
    """Codex pass 1, P2: A, B, A again returned the old A while B stayed current."""
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# A")
    b = _revise(app_engine, sid, id=str(note), base_version=1, markdown="# B")
    c = _revise(app_engine, sid, id=str(note), base_version=2, markdown="# C")
    back = _revise(app_engine, sid, id=str(note), base_version=3, markdown="# B")
    assert back["version"] == 4 and back["id"] not in (b["id"], c["id"])
    assert _read(app_engine, sid, id=str(note))["markdown"] == "# B"


def test_a_retry_after_the_mirror_wrote_its_bookkeeping_is_the_same_version(owner_engine, app_engine):
    """Codex pass 1, P2: mirror state (quiz_mirrored_hash, doc ids) is not what the revision says."""
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# A")
    got = _revise(app_engine, sid, id=str(note), base_version=1, markdown="# B")
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET meta = meta || CAST(:m AS jsonb) WHERE id = :i"),
                  {"m": '{"quiz_mirrored_hash": "x", "doc_id": "d", "mirrored_hash": "h", "doc_text": "t"}', "i": got["id"]})
    again = _revise(app_engine, sid, id=str(note), base_version=2, markdown="# B")
    assert again["id"] == got["id"] and again["version"] == 2


def test_a_papers_kept_key_is_checked_when_only_the_paper_changes(owner_engine, app_engine):
    """Codex pass 1, P2: the key that will be stored is checked, given or kept."""
    sid = _student(owner_engine)
    paper = _submission(app_engine, sid, "mock_exam", "# Midterm\n\n1. Q.", {"answer_key": "1. A"},
                        item_kind="mock_exam")
    # A paper from before, in Markdown, rewritten in LaTeX with its old key kept: the key must be LaTeX too.
    with pytest.raises(tools.ToolError, match="answer key is not a LaTeX document"):
        _revise(app_engine, sid, id=str(paper), base_version=1, markdown=tex("1. Q, clearer."))


def test_the_list_pages_so_older_work_is_never_out_of_reach(owner_engine, app_engine):
    """Codex pass 1, P2: a course filter after a global cap hid older classes' work."""
    sid = _student(owner_engine)
    for i in range(45):
        _submission(app_engine, sid, "notes", f"# N{i}", title=f"PHY-1021: Chapter {i}")
    first = _read(app_engine, sid)
    assert len(first["finished"]) == 40 and first["more"] is True
    rest = _read(app_engine, sid, page=1)
    assert len(rest["finished"]) == 5 and rest["more"] is False


def test_a_revision_keeps_the_docs_baseline_so_the_students_doc_edits_are_read_back(owner_engine, app_engine):
    """Codex pass 2, P1: without the baseline the read-back skipped the Doc and the mirror wrote over it."""
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# A", {"doc_id": "d1", "doc_text": "A as mirrored"})
    got = _revise(app_engine, sid, id=str(note), base_version=1, markdown="# B")
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE id = :i"), {"i": got["id"]}).scalar_one()
    assert meta["doc_id"] == "d1" and meta["doc_text"] == "A as mirrored"


def test_an_edit_from_an_older_read_keeps_the_newest_answer_key(owner_engine, app_engine, monkeypatch):
    """Codex pass 2, P1: a site save that read version 1 before a revise wrote version 2 must not put
    version 1's key back: what is carried is taken from the newest version, under the lock."""
    from studybuddy_server import documents
    sid = _student(owner_engine)
    paper = _submission(app_engine, sid, "mock_exam", tex("P"), {"answer_key": tex("key A")}, item_kind="mock_exam")
    stale = documents.latest_for_edit(app_engine, sid, paper)
    _revise(app_engine, sid, id=str(paper), base_version=1, markdown=tex("P"), answer_key_markdown=tex("key B"))
    monkeypatch.setattr(documents, "latest_for_edit", lambda *a: stale)
    # A LaTeX paper is compiled with the key it will carry (2026-11-17): one compiled with the stale key is refused,
    # so the site says "Not saved" and the student saves again from the newest, rather than key A coming back.
    with pytest.raises(documents.Stale, match="answer key changed"):
        documents.save_edit(app_engine, sid, paper, tex("P, edited on the site"))
    with student_scope(app_engine, sid) as c:
        meta = c.execute(text("SELECT meta FROM submissions WHERE item_id = (SELECT item_id FROM submissions "
                              "WHERE id = :i) ORDER BY version DESC LIMIT 1"), {"i": paper}).scalar_one()
    assert meta["answer_key"] == tex("key B")


def test_a_course_with_no_work_is_an_empty_page(owner_engine, app_engine):
    sid = _student(owner_engine)
    _submission(app_engine, sid, "notes", "# N")
    assert _read(app_engine, sid, course="ART-2000") == {"finished": [], "more": False}


def test_revise_needs_the_draft_scope_as_every_filing_does(owner_engine, app_engine):
    """Found by verify-studybuddy on train 75: the write door asks only for admin, but a revision files work under the
    student's name, so a connection the student did not give `draft` may not make one."""
    sid = _student(owner_engine)
    note = _submission(app_engine, sid, "notes", "# A")
    args = {"what": "revise", "args": {"id": str(note), "base_version": 1, "markdown": "# B"}}
    with pytest.raises(tools.ToolError, match="scope_denied: draft"):
        tools.call(app_engine, sid, "studybuddy_write", args, {"id": "c1", "scopes": ["read", "admin"]})
    got = tools.call(app_engine, sid, "studybuddy_write", args, {"id": "c1", "scopes": ["read", "admin", "draft"]})
    assert got["version"] == 2
    read = {"what": "finished", "args": {"id": str(note)}}
    assert tools.call(app_engine, sid, "studybuddy_read", read, {"id": "c1", "scopes": ["read"]})["markdown"] == "# B"
