"""Mock exams in LaTeX (Ari, 2026-11-17: what the student sees is a typeset paper). The agent writes the paper and
its answer key as two exam-class documents; StudyBuddy compiles both in its sandbox when they are handed in, refuses one
that does not compile with the error, and serves the PDF (paper, then key) and the LaTeX."""
import io
import json
import re
import shutil
import uuid
import zipfile
from datetime import date
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy import text

from studybuddy_server import documents, google_mirror, srs, tools
from studybuddy_server.db import student_scope
from tests.server.latex_papers import KEY, PAPER, _compiled, _pdf, compiles  # noqa: F401
from tests.server.test_connector import _connect, _sid, _sign_in, _stage, _tool, client  # noqa: F401

def _exam(client, app_engine):
    _sign_in(client)
    _, tok = _connect(client)
    sid = _sid(client, app_engine)
    return sid, tok["access_token"], _stage(app_engine, sid, kind="mock_exam", title="ECO: exam 2")


def test_the_brief_asks_for_latex_in_the_packages_the_server_carries():
    layout = tools._as_handed("mock_exam", {})["layout"]
    assert "\\documentclass" in layout and "exam" in layout and "Unicode" not in layout
    for name in tools.MOCK_PACKAGES + tools.MOCK_TIKZ:
        assert name in layout


def test_the_image_warms_the_exam_class_and_every_package_the_brief_allows():
    root = Path(__file__).resolve().parents[2]
    docker = (root / "Dockerfile").read_text()
    warm = (root / "docker" / "warm-mock.tex").read_text()
    assert "warm-mock.tex" in docker
    assert re.search(r"\\documentclass(\[[^\]]*\])?\{exam\}", warm)
    for name in tools.MOCK_PACKAGES + tools.MOCK_TIKZ:
        assert name in warm, f"{name} is not warmed in the image: a confined compile has no network"


def test_a_markdown_paper_is_refused_and_told_to_write_latex(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    why, err = _tool(client, tok, "submit_mock_exam",
                     {"id": exam, "paper_markdown": "**1.** Q", "answer_key_markdown": "1. A"})
    assert err and "\\documentclass" in why and "exam" in why
    assert compiles == []


def test_a_package_the_server_does_not_carry_is_refused_by_name(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    why, err = _tool(client, tok, "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER.replace("{amsmath,pgfplots}", "{amsmath,minted}"),
                      "answer_key_markdown": KEY})
    assert err and "minted" in why and "pgfplots" in why
    why, err = _tool(client, tok, "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY.replace("{exam}", "{beamer}")})
    assert err and "answer key" in why and "beamer" in why
    why, err = _tool(client, tok, "submit_mock_exam",
                     {"id": exam, "paper_markdown": PAPER.replace("\\begin{document}",
                                                                  "\\usetikzlibrary{shadows.blur}\\begin{document}"),
                      "answer_key_markdown": KEY})
    assert err and "shadows.blur" in why
    assert compiles == []


def test_a_paper_that_does_not_compile_is_refused_with_its_error(client, app_engine, monkeypatch):
    sid, tok, exam = _exam(client, app_engine)
    log = "draft.tex did not compile:\nerror: draft.tex:5: ! Undefined control sequence.\n" + "noise\n" * 500
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (None, "answer key: " + log))
    why, err = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert err and "Undefined control sequence" in why and "answer key" in why and len(why) < 2500
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions")).scalar_one() == 0


def test_a_compiled_paper_is_kept_with_its_pdf_and_its_latex(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    out, err = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert not err and out["version"] == 1 and compiles == [(PAPER, KEY)]
    again, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert again["duplicate"]
    vid = uuid.UUID(out["version_id"])
    assert documents.formats_for("mock_exam", tex=True) == ["pdf", "tex"]
    name, data, media = documents.build(app_engine, sid, vid, "pdf")
    assert name.endswith(".pdf") and media.startswith("application/pdf")
    assert [t[1] for t in pymupdf.open(stream=data).get_toc()] == ["Paper", "Answer key"]
    assert len(compiles) == 2, "the PDF kept at submit is served, not compiled again"
    name, data, media = documents.build(app_engine, sid, vid, "tex")
    files = zipfile.ZipFile(io.BytesIO(data)).namelist()
    assert name.endswith(".zip") and len(files) == 2 and any("answer-key" in f for f in files)
    assert zipfile.ZipFile(io.BytesIO(data)).read(next(f for f in files if "answer-key" not in f)).decode() == PAPER
    with pytest.raises(documents.DocumentError):
        documents.build(app_engine, sid, vid, "docx")


def test_a_cut_brief_is_said_beside_the_paper_never_inside_its_latex(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET cut_readings = ARRAY['long.pdf'] WHERE id = :i"), {"i": exam})
    out, err = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert not err
    with student_scope(app_engine, sid) as c:
        row = c.execute(text("SELECT content, meta FROM submissions WHERE id = :i"), {"i": out["version_id"]}).one()
    assert row.content == PAPER and "long.pdf" in row.meta["notes_to_student"]


def test_missed_questions_are_read_from_the_compiled_paper(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    vid = uuid.UUID(out["version_id"])
    paper, key = documents.paper_texts(app_engine, sid, documents.latest_for_edit(app_engine, sid, vid))
    assert srs.numbered(paper)[2] == "Define producer surplus." and srs.numbered(key)[1] == "(b) The midpoint method."
    assert srs.add_misses(app_engine, sid, vid, [1, 2], date(2026, 11, 17)) == 2
    with student_scope(app_engine, sid) as c:
        cards = dict(c.execute(text("SELECT question, answer FROM cards")).all())
    assert cards["What is elasticity?"] == "(b) The midpoint method."
    page = client.get(f"/exam/{vid}")
    assert "Define producer surplus." in page.text and f"/work/{vid}.tex" in page.text


def test_a_latex_paper_is_revised_in_latex_and_never_copied_to_a_doc(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert not [r for r in google_mirror._latest(app_engine, sid) if str(r["id"]) == out["version_id"]]
    write = lambda args: _tool(client, tok, "studybuddy_write", {"what": "revise", "args": args})  # noqa: E731
    why, err = write({"id": out["version_id"], "base_version": 1, "markdown": "**1.** A plain question"})
    assert err and "\\documentclass" in why
    new_paper = PAPER.replace("Define producer surplus.", "Define consumer surplus.")
    got, err = write({"id": out["version_id"], "base_version": 1, "markdown": new_paper})
    assert not err and got["version"] == 2 and got["pdf"].endswith(".pdf") and "docx" not in got
    assert compiles[-1] == (new_paper, KEY), "the kept key is compiled with the new paper"
    name, _, _ = documents.build(app_engine, sid, uuid.UUID(got["id"]), "pdf")
    assert len(compiles) == 2


def test_a_markdown_paper_from_before_still_reads_and_downloads_as_it_did(client, app_engine):
    sid, tok, exam = _exam(client, app_engine)
    with student_scope(app_engine, sid) as c:
        vid = c.execute(text(
            "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
            "VALUES (:s, :i, 'mock_exam', 1, 'h', '**1.** Old question', :m) RETURNING id"),
            {"s": sid, "i": exam, "m": json.dumps({"answer_key": "1. Old answer"})}).scalar_one()
    assert documents.formats_for("mock_exam") == ["pdf", "docx", "md"]
    assert documents.build(app_engine, sid, vid, "md")[1].decode().startswith("**1.** Old question")


def test_the_mark_is_set_above_the_title_of_each_document_and_shipped_beside_it(monkeypatch):
    seen = []
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, files=None: (seen.append((src, files)), (_pdf("x"), "compiled"))[1])
    assert documents.compile_paper(PAPER, KEY)[0] is not None
    for src, files in seen:
        assert files == {documents.MARK_NAME: documents.MARK}
        head, body = src.split("\\begin{document}", 1)
        assert "\\usepackage{graphicx}" in head and body.lstrip().startswith("\\noindent\\includegraphics")
    assert seen[0][0].replace(documents.MARKED_TOP, "").replace(documents.MARKED_HEAD, "").replace(
        "\\noprintanswers\n", "") == PAPER
    assert "\\printanswers\n" in seen[1][0] and "\\noprintanswers" not in seen[1][0]


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_real_exam_compiles_in_the_sandbox_as_paper_then_key():
    pdf, log = documents.compile_paper(PAPER, KEY)
    assert pdf is not None, log
    doc = pymupdf.open(stream=pdf)
    assert [t[1] for t in doc.get_toc()] == ["Paper", "Answer key"]
    # StudyBuddy's mark above the title, on the paper and on its key, as on every study PDF StudyBuddy makes (Ari, 2026-11-17).
    key_first = doc.get_toc()[1][2] - 1
    assert doc[0].get_images() and doc[key_first].get_images()
    assert set(srs.numbered(documents.pages_text(doc[:key_first]))) == {1, 2}


# ------------------------------------------------------------------ Codex pass 1

def test_a_site_edit_of_a_latex_paper_is_checked_compiled_and_kept_with_its_pdf(client, app_engine, compiles,
                                                                                 monkeypatch):
    sid, tok, exam = _exam(client, app_engine)
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    vid = uuid.UUID(out["version_id"])
    # A comment before \documentclass is still LaTeX, never Markdown that the mirror would copy.
    commented = "% corrected title\n" + PAPER.replace("producer", "consumer")
    new = documents.save_edit(app_engine, sid, vid, commented)
    assert documents.is_tex({"kind": "mock_exam", "content": commented}) and compiles[-1] == (commented, KEY)
    assert documents.build(app_engine, sid, new, "pdf")[1]
    with pytest.raises(documents.DocumentError, match="LaTeX too"):
        documents.save_edit(app_engine, sid, new, "**1.** Now it is Markdown")
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (None, "paper: x\n! Missing $ inserted."))
    with pytest.raises(documents.DocumentError, match="Missing"):
        documents.save_edit(app_engine, sid, new, PAPER + "% broken")
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT max(version) FROM submissions WHERE item_id = :i"), {"i": exam}).scalar() == 2


def test_a_download_never_compiles(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    vid = uuid.UUID(out["version_id"])
    with student_scope(app_engine, sid) as c:
        c.execute(text("DELETE FROM submission_files WHERE submission_id = :i"), {"i": vid})
    for _ in range(3):
        with pytest.raises(documents.DocumentError, match="no PDF"):
            documents.build(app_engine, sid, vid, "pdf")
    assert len(compiles) == 1
    # The same words handed in again repair it.
    again, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert again["duplicate"] and documents.build(app_engine, sid, vid, "pdf")[1]


def test_package_options_are_held_to_what_the_image_warmed(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    ok = PAPER.replace("\\usepackage{amsmath,pgfplots}", "\\usepackage{amsmath,pgfplots}\\usepackage[margin=1in]{geometry}"
                       "\\usepackage[table,dvipsnames]{xcolor}")
    assert not _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": ok, "answer_key_markdown": KEY})[1]
    bad = PAPER.replace("{amsmath,pgfplots}", "[fleqn]{amsmath}\\usepackage{pgfplots}")
    why, err = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": bad, "answer_key_markdown": KEY})
    assert err and "amsmath[fleqn]" in why


def test_a_paper_whose_mark_cannot_be_set_is_refused(client, app_engine, monkeypatch):
    sid, tok, exam = _exam(client, app_engine)
    spaced = PAPER.replace("\\begin{document}", "\\begin {document}")
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: _compiled(p, k))
    why, err = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": spaced, "answer_key_markdown": KEY})
    assert err and "\\begin{document} once" in why
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (
        documents.merge_paper(_pdf("1. Q", mark=False), _pdf("1. A")), "compiled"))
    why, err = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert err and "mark did not land on the paper" in why


def test_a_cut_brief_is_told_beside_the_pdf_and_on_the_exam_page(client, app_engine, compiles):
    sid, tok, exam = _exam(client, app_engine)
    with student_scope(app_engine, sid) as c:
        c.execute(text("UPDATE work_items SET cut_readings = ARRAY['long.pdf'] WHERE id = :i"), {"i": exam})
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert "long.pdf" in out["tell_student"]
    assert "long.pdf" in client.get(f"/exam/{out['version_id']}").text


# ------------------------------------------------------------------ Codex pass 2

def test_only_questions_are_numbered_and_the_class_takes_only_its_warmed_options():
    with pytest.raises(documents.DocumentError, match="Number nothing but the questions"):
        documents.check_paper_tex("paper", PAPER.replace("Define producer surplus.",
                                                         "Rank: \\begin{enumerate}\\item a\\end{enumerate}"))
    documents.check_paper_tex("paper", PAPER.replace("Define producer surplus.",
                                                     "Rank: \\begin{parts}\\part a\\end{parts} \\begin{itemize}\\item b\\end{itemize}"))
    with pytest.raises(documents.DocumentError, match="fleqn"):
        documents.check_paper_tex("paper", PAPER.replace("[11pt]", "[11pt,fleqn]"))
    documents.check_paper_tex("paper", PAPER.replace("[11pt]", "[12pt,addpoints,answers]"))


def test_comments_are_read_as_tex_reads_them():
    # An escaped backslash then % starts a comment: the load after it is not read.
    documents.check_paper_tex("paper", PAPER.replace("\\begin{document}", "\\\\% \\usepackage{minted}\n\\begin{document}"))
    # The mark goes at the \begin{document} outside a comment.
    marked = documents._marked("% \\begin{document} is below\n" + PAPER)
    assert marked.index(documents.MARKED_HEAD) > marked.index("{exam}") and marked.startswith("% \\begin{document} is below")


def test_a_question_in_the_second_column_is_a_question():
    doc = pymupdf.open()
    page = doc.new_page()
    for x, y, words in ((60, 80, "1."), (80, 80, "Define surplus."), (60, 100, "2."), (80, 100, "Define DWL."),
                        (320, 80, "3."), (340, 80, "Define rent.")):
        page.insert_text((x, y), words)
    assert set(srs.numbered(documents.pages_text(doc))) == {1, 2, 3}


def test_two_compiles_run_at_a_time(monkeypatch):
    import threading
    import time
    running, most = [0], [0]
    lock = threading.Lock()

    def slow(src, timeout=300, files=None):
        with lock:
            running[0] += 1
            most[0] = max(most[0], running[0])
        time.sleep(0.05)
        with lock:
            running[0] -= 1
        return _pdf("x"), "compiled"
    monkeypatch.setattr(documents, "compile_tex", slow)
    threads = [threading.Thread(target=documents.compile_paper, args=(PAPER, KEY)) for _ in range(5)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert most[0] <= 2


def test_the_site_saves_a_latex_paper_off_the_event_loop(client, app_engine, compiles):
    import inspect
    from studybuddy_server import app as app_module
    assert "run_in_threadpool(documents.save_edit" in inspect.getsource(app_module)
    sid, tok, exam = _exam(client, app_engine)
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    from tests.server.test_connector import _csrf
    saved = client.post(f"/work/{out['version_id']}/edit", data={"csrf": _csrf(client), "content": PAPER + "% edited"},
                        follow_redirects=False)
    assert saved.status_code == 303 and compiles[-1] == (PAPER + "% edited", KEY)


def test_a_docs_edit_cannot_make_a_paper_latex(owner_engine, app_engine):
    from tests.server.test_documents import _student, _submission
    sid = _student(owner_engine)
    paper = _submission(app_engine, sid, "mock_exam", "# Midterm\n\n1. Q.",
                        {"answer_key": "1. A", "doc_id": "d1", "doc_text": "# Midterm\n\n1. Q."}, item_kind="mock_exam")

    class Drive:
        def files(self):
            return self

        def export(self, fileId, mimeType):
            return self

        def execute(self):
            return PAPER.encode()
    monkey = google_mirror._export_text
    google_mirror._export_text = lambda drive, file_id: PAPER
    try:
        report = google_mirror.MirrorReport()
        google_mirror.read_back(app_engine, sid, Drive(), report)
    finally:
        google_mirror._export_text = monkey
    with student_scope(app_engine, sid) as c:
        assert c.execute(text("SELECT count(*) FROM submissions WHERE id <> :p"), {"p": paper}).scalar() == 0
    assert any("LaTeX" in n for n in report.notes)


# ------------------------------------------------------------------ Codex pass 3 and the security review

def test_every_compiling_call_runs_off_the_event_loop():
    from studybuddy_server import inclaude
    call = lambda name, what=None: {"method": "tools/call", "params": {"name": name, "arguments": {"what": what} if what else {}}}  # noqa: E731
    for name, what in (("submit_mock_exam", None), ("studybuddy_write", "mock_exam"), ("studybuddy_write", "revise"),
                       ("mock_exam", None), ("revise", None)):
        assert inclaude.heavy(call(name, what)), (name, what)
    assert not inclaude.heavy(call("studybuddy_write", "remember"))


def test_a_compile_waits_for_a_slot_only_so_long(monkeypatch):
    monkeypatch.setattr(documents, "COMPILE_WAIT", 0.05)
    held = [documents._COMPILES.acquire() for _ in range(2)]
    try:
        pdf, log = documents.compile_paper(PAPER, KEY)
        assert pdf is None and log.startswith("busy:")
        with pytest.raises(documents.DocumentError, match="compiling other papers"):
            documents.paper_pdf(PAPER, KEY)
    finally:
        for _ in held:
            documents._COMPILES.release()


def test_the_question_label_is_coasts_whatever_the_paper_sets():
    assert "\\renewcommand{\\questionlabel}{\\thequestion.}" in documents._marked(PAPER)


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_paper_that_relabels_its_questions_still_prints_them_numbered():
    own = PAPER.replace("\\begin{document}", "\\renewcommand{\\questionlabel}{Question~\\thequestion:}\n\\begin{document}")
    pdf, log = documents.compile_paper(own, KEY)
    assert pdf is not None, log
    doc = pymupdf.open(stream=pdf)
    assert set(srs.numbered(documents.pages_text(doc[:doc.get_toc()[1][2] - 1]))) == {1, 2}


def test_a_save_that_read_markdown_is_refused_once_the_paper_became_latex(client, app_engine, compiles, monkeypatch):
    sid, tok, exam = _exam(client, app_engine)
    with student_scope(app_engine, sid) as c:
        old = c.execute(text(
            "INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
            "VALUES (:s, :i, 'mock_exam', 1, 'h', '**1.** Old', :m) RETURNING id"),
            {"s": sid, "i": exam, "m": json.dumps({"answer_key": "1. A"})}).scalar_one()
    stale = documents.latest_for_edit(app_engine, sid, old)
    documents.save_edit(app_engine, sid, old, PAPER, answer_key=KEY)          # made LaTeX meanwhile
    monkeypatch.setattr(documents, "latest_for_edit", lambda *a: stale)
    with pytest.raises(documents.Stale, match="became a LaTeX paper"):
        documents.save_edit(app_engine, sid, old, "**1.** Old, edited")


# ------------------------------------------------------------------ Codex pass 4

def test_a_compiling_tool_is_heavy_whatever_rides_along():
    from studybuddy_server import inclaude
    for name in ("submit_mock_exam", "mock_exam", "revise"):
        assert inclaude.heavy({"method": "tools/call", "params": {"name": name, "arguments": {"what": "mock_exam"}}})


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_paper_that_restyles_its_question_counter_still_prints_them_numbered():
    roman = PAPER.replace("\\begin{document}", "\\renewcommand{\\thequestion}{\\Roman{question}}\n\\begin{document}")
    assert documents.paper_pdf(roman, KEY)


def test_a_paper_whose_questions_cannot_all_be_read_is_refused(monkeypatch):
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (
        documents.merge_paper(_pdf("1. What is elasticity?"), _pdf("1. (b)\n2. Received minus cost.")), "compiled"))
    with pytest.raises(documents.DocumentError, match="question 2 on the paper"):
        documents.paper_pdf(PAPER, KEY)
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (
        documents.merge_paper(_pdf("1. Q\n2. Q"), _pdf("1. (b)")), "compiled"))
    with pytest.raises(documents.DocumentError, match="question 2 on the answer key"):
        documents.paper_pdf(PAPER, KEY)
    with pytest.raises(documents.DocumentError, match="question any"):
        documents.paper_pdf(PAPER.replace("\\question", "\\item"), KEY)


# ------------------------------------------------------------------ train 87 review

@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_title_page_that_would_leave_the_mark_alone_is_refused():
    titled = PAPER.replace("\\begin{document}", "\\title{ECO-1010 Mock}\\author{}\\date{}\n\\begin{document}\n\\maketitle")
    with pytest.raises(documents.DocumentError, match="page of its own before the paper"):
        documents.paper_pdf(titled, KEY)
    headed = titled.replace("\\begin{document}", "\\pagestyle{headandfoot}\\firstpageheader{ECO-1010}{Mock}{Nov 18}\n"
                            "\\begin{document}")
    with pytest.raises(documents.DocumentError, match="page of its own"):
        documents.paper_pdf(headed, KEY)
    assert documents.paper_pdf(PAPER, KEY)


def test_a_retry_never_replaces_a_versions_pdf(client, app_engine, monkeypatch):
    sid, tok, exam = _exam(client, app_engine)
    pdfs = iter([_pdf("1. A\n2. B"), _pdf("1. A changed\n2. B")])
    monkeypatch.setattr(documents, "compile_paper", lambda p, k, timeout=120: (
        documents.merge_paper(next(pdfs), _pdf("1. a\n2. b")), "compiled"))
    out, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    first = documents.build(app_engine, sid, uuid.UUID(out["version_id"]), "pdf")[1]
    again, _ = _tool(client, tok, "submit_mock_exam", {"id": exam, "paper_markdown": PAPER, "answer_key_markdown": KEY})
    assert again["duplicate"] and documents.build(app_engine, sid, uuid.UUID(out["version_id"]), "pdf")[1] == first


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_solutions_print_in_the_key_and_never_in_the_paper():
    boxed = KEY.replace("\\question Define producer surplus.",
                        "\\question Define producer surplus.\n\\begin{solution}Received minus cost.\\end{solution}")
    leaky = PAPER.replace("[11pt]", "[11pt,answers]").replace(
        "\\question Define producer surplus.", "\\question Define producer surplus.\n\\begin{solution}SECRET\\end{solution}")
    doc = pymupdf.open(stream=documents.paper_pdf(leaky, boxed))
    key_first = doc.get_toc()[1][2] - 1
    paper = "".join(p.get_text() for p in doc[:key_first])
    key = "".join(p.get_text() for p in doc[key_first:])
    assert "Received minus cost." in key and "SECRET" not in paper
