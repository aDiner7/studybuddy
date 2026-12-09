"""The reader pages wear the app (Ari, 2026-10-07): a draft, a chapter's notes, a mock
paper and the editor open in the dashboard's frame, the title once, a chapter's
diagrams as pictures and its quiz as the Classes reader's self-test."""
import json

from sqlalchemy import text

from studybuddy_server import documents
from studybuddy_server.db import student_scope
from tests.server.test_dashboard import _seed, client  # noqa: F401
from tests.server.test_editor import _ids

FLOW = "flowchart LR\n  A[Ceiling] --> B[Shortage]"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + (400).to_bytes(4, "big") + (200).to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"


def _framed(page: str) -> bool:
    return "<nav class=rail" in page and "class=pagehead" in page


def test_a_draft_reads_in_the_apps_frame_with_its_title_once(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = '# Problem set 2\n\nForce is **ma**.' WHERE id = :i"), {"i": draft})
    page = client.get(f"/work/{draft}").text
    assert _framed(page)
    assert page.count("Problem set 2</h1>") == 1, "the title once, not again from the draft's own heading"
    assert "<strong>ma</strong>" in page and "aria-current=page" in page, "the draft's class is the current row"


def test_notes_read_like_the_classes_reader(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    _, note = _ids(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE submissions SET content = :b, meta = :m WHERE id = :i"),
                  {"i": note, "b": f"# Ch 2\n\nForce.\n\n```mermaid\n{FLOW}\n```\n",
                   "m": json.dumps({"chapter": "Chapter 2", "quiz": [
                       {"question": "What is F?", "choices": ["ma", "mv"], "answer": "A) ma"}]})})
        c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, :p)"),
                  {"s": sid, "h": documents.source_hash(FLOW), "p": PNG})
    page = client.get(f"/work/{note}").text
    assert _framed(page)
    assert f'src="/diagram/{documents.source_hash(FLOW)}.png"' in page and "flowchart" not in page
    assert "class=selftest" in page and "<b>A</b><span>ma</span>" in page and "Show answer" in page
    assert " - ma - mv" not in page, "choices are a list, not one run-on line"


def test_a_mock_paper_and_the_editor_wear_the_frame(owner_engine, app_engine, client):
    sid = _seed(owner_engine, app_engine, client)
    draft, _ = _ids(app_engine, sid)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'mock_exam', 'x', 'PHY-1021: Mock midterm', '{}', 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        paper = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content) "
                               "VALUES (:s, :i, 'mock_exam', 1, 'p', '1. Define work.\n2. State F = ma.') RETURNING id"),
                          {"s": sid, "i": item}).scalar_one()
    exam = client.get(f"/exam/{paper}").text
    assert _framed(exam) and exam.count("Mock midterm</h1>") == 1 and "class=marks" in exam and "value=2" in exam
    edit = client.get(f"/work/{draft}/edit").text
    assert _framed(edit) and "textarea name=content" in edit and "class='nbody preview'" in edit


def test_a_mock_papers_answer_key_reads_with_it(owner_engine, app_engine, client):
    """Codex, 2026-10-07: the key lives in meta, not the paper; the reader and the editor's preview
    dropped it, and in Claude the downloads that carry it are taken off the page."""
    sid = _seed(owner_engine, app_engine, client)
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'mock_exam', 'k', 'PHY-1021: Mock final', '{}', 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        paper = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                               "VALUES (:s, :i, 'mock_exam', 1, 'k', '1. Define work.', :m) RETURNING id"),
                          {"s": sid, "i": item, "m": json.dumps({"answer_key": "1. Force times distance."})}).scalar_one()
    for path in (f"/work/{paper}", f"/work/{paper}/edit"):
        page = client.get(path).text
        assert "Answer key" in page and "Force times distance." in page, path


def test_a_diagram_in_an_answer_key_shows_drawn_or_as_its_source(owner_engine, app_engine, client):
    """Codex, 2026-10-07 pass 2: the key's diagrams were looked for in the paper alone, and nothing
    draws a mock paper's diagrams ahead (draw_notes is notes only), so "not drawn yet" never cleared."""
    sid = _seed(owner_engine, app_engine, client)
    other = "flowchart TD\n  X --> Y"
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, 'mock_exam', 'd', 'PHY-1021: Mock quiz', '{}', 'done') RETURNING id"),
                         {"s": sid}).scalar_one()
        paper = c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                               "VALUES (:s, :i, 'mock_exam', 1, 'd', '1. Draw it.', :m) RETURNING id"),
                          {"s": sid, "i": item, "m": json.dumps(
                              {"answer_key": f"1. See:\n\n```mermaid\n{FLOW}\n```\n\n```mermaid\n{other}\n```\n"})}).scalar_one()
        c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, :p)"),
                  {"s": sid, "h": documents.source_hash(FLOW), "p": PNG})
    page = client.get(f"/work/{paper}").text
    assert f'src="/diagram/{documents.source_hash(FLOW)}.png"' in page, "a drawn diagram in the key is a picture"
    assert "not drawn yet" not in page and "X --&gt; Y" in page, "an undrawn one is shown as its source"
