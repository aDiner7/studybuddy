"""Downloads: PDF and Word from a submission, LaTeX through Tectonic with
its log kept, the build cached, formats per kind, scope enforced."""
import io
import re
import shutil
import time
import uuid
from datetime import date

import pymupdf
import pytest
from docx import Document
from sqlalchemy import text

from studybuddy_server import documents
from studybuddy_server.db import student_scope

NOTE_MD = "# Chapter 2\n\nForce equals **mass** times acceleration.\n\n- Newton\n- Galileo\n\n```python\nF = m * a\n```\n"


def _student(owner_engine):
    with owner_engine.begin() as c:
        return c.execute(text("INSERT INTO students (google_sub, email) VALUES (:g, 'p@y.edu') RETURNING id"),
                         {"g": uuid.uuid4().hex}).scalar_one()


def _submission(app_engine, sid, kind, content, meta=None, title="PHY-1021: Chapter 2", item_kind="notes"):
    import json
    with student_scope(app_engine, sid) as c:
        item = c.execute(text("INSERT INTO work_items (student_id, kind, source_hash, title, brief, status) "
                              "VALUES (:s, :k, :h, :t, '{}', 'done') RETURNING id"),
                         {"s": sid, "k": item_kind, "h": uuid.uuid4().hex, "t": title}).scalar_one()
        return c.execute(text("INSERT INTO submissions (student_id, item_id, kind, version, content_hash, content, meta) "
                              "VALUES (:s, :i, :k, 1, :h, :c, :m) RETURNING id"),
                         {"s": sid, "i": item, "k": kind, "h": uuid.uuid4().hex, "c": content,
                          "m": json.dumps(meta or {})}).scalar_one()


def test_pdf_and_word_carry_the_note_and_the_quiz(owner_engine, app_engine):
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "notes", NOTE_MD,
                      {"chapter": "Chapter 2", "quiz": [{"question": "What is F?", "answer": "ma",
                                                         "choices": ["ma", "mv"]}]})
    name, data, media = documents.build(app_engine, sid, sub, "pdf")
    assert name == "PHY-1021-Chapter-2.pdf" and media == "application/pdf" and data[:5] == b"%PDF-"
    pdf_text = "".join(p.get_text() for p in pymupdf.open(stream=data, filetype="pdf"))
    assert "Chapter 2" in pdf_text and "mass" in pdf_text and "What is F?" in pdf_text and "F = m * a" in pdf_text
    assert "Answers" in pdf_text and "AI watermark" in pdf_text
    name, data, media = documents.build(app_engine, sid, sub, "docx")
    assert name.endswith(".docx")
    d = Document(__import__("io").BytesIO(data))
    texts = [p.text for p in d.paragraphs]
    styles = [p.style.name for p in d.paragraphs]
    assert "Chapter 2" in texts and "Heading 1" in styles and "List Bullet" in styles
    assert any("Force equals mass times acceleration." == t for t in texts)
    assert any("What is F?" in t for t in texts)
    name, data, _ = documents.build(app_engine, sid, sub, "md")
    assert b"## Quiz" in data


def test_study_material_carries_coasts_mark_and_homework_does_not(owner_engine, app_engine):
    """Notes and mock papers show StudyBuddy's mark; a homework draft is handed in, so it stays plain (Ari, 2026-11-14)."""
    sid = _student(owner_engine)
    for kind, item, branded in (("notes", "notes", True), ("mock_exam", "mock_exam", True), ("doc", "homework", False),
                                ("notes", "homework", False)):    # homework sent through submit_notes stays plain
        sub = _submission(app_engine, sid, kind, NOTE_MD, item_kind=item)
        pdf = pymupdf.open(stream=documents.build(app_engine, sid, sub, "pdf")[1], filetype="pdf")
        # The mark is one picture and no text: a page's first words are the note's own (Codex, train 75).
        assert len(pdf[0].get_images()) == (1 if branded else 0), kind
        assert pdf[0].get_text().lstrip().startswith("StudyBuddy draft,"), kind      # the subtitle, as before the mark
        d = Document(io.BytesIO(documents.build(app_engine, sid, sub, "docx")[1]))
        top = d.sections[0].header.paragraphs[0]
        assert ("<pic:pic" in top._p.xml) is branded and top.text.strip() == "", kind
    html = documents.to_html(documents.Doc("Ch 1", "Body."), brand=True)
    assert html.startswith('<p class=brand><img src="data:image/png;base64,') and 'alt="StudyBuddy"' in html
    assert re.sub(r"<[^>]+>", "", html.split("</p>", 1)[0]) == "", "the mark holds no text"
    assert "class=brand" not in documents.to_html(documents.Doc("Ch 1", "Body."))


def test_builds_are_cached_and_formats_follow_the_kind(owner_engine, app_engine, monkeypatch):
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "doc", "# Essay\n\nBody.")
    documents.build(app_engine, sid, sub, "pdf")
    monkeypatch.setattr(documents, "pdf_bytes", lambda *a, **k: (_ for _ in ()).throw(AssertionError("rebuilt")))
    _, again, _ = documents.build(app_engine, sid, sub, "pdf")
    assert again[:5] == b"%PDF-"
    with pytest.raises(documents.DocumentError):
        documents.build(app_engine, sid, sub, "tex")
    src = _submission(app_engine, sid, "source", "print(1)\n", {"filename": "lab1.py"})
    assert documents.build(app_engine, sid, src, "txt")[0] == "lab1.py"
    with pytest.raises(documents.DocumentError):
        documents.build(app_engine, sid, src, "pdf")
    assert documents.formats_for("tex") == ["pdf", "tex"] and documents.formats_for("notes") == ["pdf", "docx", "md"]


def test_another_students_submission_is_a_key_error(owner_engine, app_engine):
    a, b = _student(owner_engine), _student(owner_engine)
    sub = _submission(app_engine, a, "doc", "x")
    with pytest.raises(KeyError):
        documents.build(app_engine, b, sub, "pdf")


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_latex_compiles_through_tectonic_and_keeps_the_log(owner_engine, app_engine):
    sid = _student(owner_engine)
    good = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}Hello $x^2$\\end{document}")
    name, data, media = documents.build(app_engine, sid, good, "pdf")
    assert data[:5] == b"%PDF-" and media == "application/pdf"
    assert documents.log_for(app_engine, sid, good) == "compiled"
    assert documents.build(app_engine, sid, good, "tex")[1].startswith(b"\\documentclass")
    bad = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}\\undefinedmacro")
    with pytest.raises(documents.DocumentError):
        documents.build(app_engine, sid, bad, "pdf")
    assert "did not compile" in documents.log_for(app_engine, sid, bad)


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_a_draft_cannot_read_the_servers_files(owner_engine, app_engine, tmp_path, monkeypatch):
    """Codex pass B: a canary outside the job directory never reaches the
    PDF or the log; the environment holds no secret to name."""
    canary = tmp_path / "canary.txt"
    canary.write_text("CANARY-7f3a9c")
    monkeypatch.setenv("STUDYBUDDY_MASTER_KEYS", "k1:SECRET-MASTER-KEY-VALUE")
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "tex",
                      "\\documentclass{article}\\begin{document}Hi \\input{" + str(canary) + "}\\end{document}")
    try:
        _, data, _ = documents.build(app_engine, sid, sub, "pdf")
        body = "".join(p.get_text() for p in pymupdf.open(stream=data, filetype="pdf"))
    except documents.DocumentError:
        body = documents.log_for(app_engine, sid, sub) or ""
    assert "CANARY-7f3a9c" not in body and "SECRET-MASTER-KEY-VALUE" not in body


def test_a_draft_that_did_not_compile_is_not_compiled_again_until_it_changes(owner_engine, app_engine, monkeypatch):
    """deepsec, 2026-11-21: a draft whose compile failed kept no PDF, so every download compiled it again. The
    failure is kept against the source's hash and given back until the source changes."""
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}\\broken")
    calls = []
    monkeypatch.setattr(documents, "compile_tex",
                        lambda src, timeout=300, **kw: (calls.append(src), (None, "! Undefined control sequence."))[1])
    for _ in range(3):
        with pytest.raises(documents.DocumentError, match="did not compile"):
            documents.build(app_engine, sid, sub, "pdf")
    assert len(calls) == 1
    assert documents.log_for(app_engine, sid, sub) == "! Undefined control sequence.", "the log reads as the compiler's"
    with owner_engine.begin() as c:
        c.execute(text("UPDATE submissions SET content = :c WHERE id = :i"),
                  {"c": "\\documentclass{article}\\begin{document}ok\\end{document}", "i": sub})
    monkeypatch.setattr(documents, "compile_tex",
                        lambda src, timeout=300, **kw: (calls.append(src), (b"%PDF-1", "compiled"))[1])
    assert documents.build(app_engine, sid, sub, "pdf")[1] == b"%PDF-1" and len(calls) == 2


def test_downloads_of_one_broken_draft_at_once_compile_it_once(owner_engine, app_engine, monkeypatch):
    """Whole-train review, train 117: requests for the same broken draft that arrived together each read an empty
    log and compiled it, spending the slots the papers and resumes share. The second waits and takes the first's
    held failure."""
    import threading
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}\\broken")
    calls, started = [], threading.Event()

    def slow(src, timeout=300, **kw):
        calls.append(src)
        started.set()
        time.sleep(0.5)
        return None, "! Undefined control sequence."
    monkeypatch.setattr(documents, "compile_tex", slow)
    errors = []

    def download():
        try:
            documents.build(app_engine, sid, sub, "pdf")
        except documents.DocumentError as e:
            errors.append(str(e))
    first = threading.Thread(target=download)
    first.start()
    started.wait(5)
    second = threading.Thread(target=download)
    second.start()
    first.join(10)
    second.join(10)
    assert len(calls) == 1 and len(errors) == 2 and all("did not compile" in e for e in errors)
    assert documents._SAME_SOURCE == {}


def test_a_download_reads_the_cache_only_once_no_one_else_is_compiling_its_source(owner_engine, app_engine,
                                                                                 monkeypatch):
    """Whole-train review of train 117, pass 2: a request could read an empty cache, pause, and compile after
    another had just kept a failure. The cache read is inside the per-source turn, so it reads what the other kept."""
    import threading
    sid = _student(owner_engine)
    body = "\\documentclass{article}\\begin{document}\\broken"
    sub = _submission(app_engine, sid, "tex", body)
    calls, errors = [], []
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, **kw: (calls.append(src), (None, "x"))[1])
    source = documents.hashlib.sha256(body.encode()).hexdigest()

    def download():
        try:
            documents.build(app_engine, sid, sub, "pdf")
        except documents.DocumentError as e:
            errors.append(str(e))
    with documents._one_at_a_time(f"{sub}:{source}"):           # another request's turn on this source
        waiter = threading.Thread(target=download)
        waiter.start()
        time.sleep(0.3)
        held = f"{documents._FAILED_TEX}{source} until {int(documents._wall() + documents.FAILED_FOR)}\n"
        documents._keep(app_engine, sid, sub, "log", (held + "! Undefined control sequence.").encode())
    waiter.join(10)
    assert calls == [] and errors and "did not compile" in errors[0] and documents._SAME_SOURCE == {}


def test_a_failed_draft_is_held_for_a_while_not_for_good(owner_engine, app_engine, monkeypatch):
    """Codex gate pass 1: a compile can fail for the server's sake (Tectonic killed, a package missing from the
    cache), and a failure held for good would refuse a good draft after the server recovered."""
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}x\\end{document}")
    calls = []
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, **kw: (calls.append(src), (None, "killed"))[1])
    for _ in range(2):
        with pytest.raises(documents.DocumentError, match="did not compile"):
            documents.build(app_engine, sid, sub, "pdf")
    assert len(calls) == 1
    now = documents._wall()
    monkeypatch.setattr(documents, "_wall", lambda: now + documents.FAILED_FOR + 1)
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, **kw: (calls.append(src), (b"%PDF-1", "ok"))[1])
    assert documents.build(app_engine, sid, sub, "pdf")[1] == b"%PDF-1" and len(calls) == 2


def test_a_draft_download_reads_its_pdf_and_log_in_one_scope(owner_engine, app_engine, monkeypatch):
    """Codex gate pass 1: the held-failure check read the log in a scope of its own, two statements more on every
    first download. The PDF and the log are read together, so a first download costs what it did; counted."""
    from sqlalchemy import event
    sid = _student(owner_engine)

    def counted(sub):
        queries = []
        listen = lambda *a: queries.append(a[2])        # noqa: E731
        event.listen(app_engine, "before_cursor_execute", listen)
        try:
            documents.build(app_engine, sid, sub, "pdf")
        except documents.DocumentError:
            pass
        finally:
            event.remove(app_engine, "before_cursor_execute", listen)
        return len(queries)
    good = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}ok\\end{document}")
    bad = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}\\broken")
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, **kw: (
        (b"%PDF-1", "compiled") if "broken" not in src else (None, "! Undefined control sequence.")))
    assert {"cold": counted(good), "warm": counted(good), "failed": counted(bad), "held": counted(bad)} == {
        "cold": 8, "warm": 4, "failed": 6, "held": 4}


def test_a_server_without_latex_is_not_held_as_a_failed_draft(owner_engine, app_engine, monkeypatch):
    """No engine is the server's state, not the draft's: the next download tries again."""
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}x\\end{document}")
    calls = []
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, **kw: (
        calls.append(src), (None, documents.NO_ENGINE + ": not on PATH"))[1])
    for _ in range(2):
        with pytest.raises(documents.DocumentError):
            documents.build(app_engine, sid, sub, "pdf")
    assert len(calls) == 2


def test_a_latex_draft_download_shares_the_paper_compile_slots(owner_engine, app_engine, monkeypatch):
    """deepsec, 2026-11-21: a draft compiled on download with no slot and a 300 s ceiling, so a few
    downloads at once could hold every worker. It takes a slot as a paper does, or is refused."""
    import threading
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "tex", "\\documentclass{article}\\begin{document}x\\end{document}")
    seen = {}
    monkeypatch.setattr(documents, "compile_tex", lambda src, timeout=300, **kw: (seen.setdefault("t", timeout), (b"%PDF-1", "ok"))[1])
    full = threading.BoundedSemaphore(1)
    full.acquire()
    monkeypatch.setattr(documents, "_COMPILES", full)
    monkeypatch.setattr(documents, "COMPILE_WAIT", 0)
    with pytest.raises(documents.DocumentError, match="busy"):
        documents.build(app_engine, sid, sub, "pdf")
    assert "t" not in seen, "nothing compiled while every slot was taken"
    full.release()
    assert documents.build(app_engine, sid, sub, "pdf")[1] == b"%PDF-1"
    assert seen["t"] <= 120 and full.acquire(blocking=False), "the slot was given back"


def test_no_engine_is_a_readable_reason(monkeypatch):
    monkeypatch.setattr(documents, "compile_pdf", lambda tex, timeout=300, **kw: (_ for _ in ()).throw(
        documents.LatexUnavailable("no LaTeX engine on PATH")))
    pdf, log = documents.compile_tex("\\documentclass{article}")
    assert pdf is None and "no LaTeX engine" in log


def test_raw_html_in_a_draft_is_stripped_and_markdown_survives():
    """Markdown passes raw HTML through, and a Doc collaborator or a
    copied-in assignment description can put markup in a draft. A <base>
    would redirect the edit form's POST; a meta refresh is outside CSP
    (security review 2026-09-11). The allow-list keeps what Markdown emits."""
    md = ("# T\n\n<base href=\"https://evil.example/\">\n"
          "<meta http-equiv=\"refresh\" content=\"0;url=https://evil.example/\">\n"
          "<form action=\"https://evil.example/\"><input name=tok></form>\n"
          "<script>alert(1)</script>\n<a href=\"javascript:alert(1)\">x</a>\n"
          "<a href=\"data:text/html,<script>alert(1)</script>\">y</a>\n\n"
          "Force equals **mass** times *a*.\n\n- Newton\n\n"
          "| a | b |\n|---|---|\n| 1 | 2 |\n\n```python\nF = m * a\n```\n"
          "[ok](https://canvas.yu.edu/x) ![d](diagram1.png)\n")
    html = documents.to_html(documents.Doc("T", md), subtitle="s", render=None)
    for bad in ("<base", "<meta", "<form", "<input", "<script", "javascript:", "data:text",
                "evil.example"):
        assert bad not in html, bad
    for good in ("<h1>T</h1>", "<strong>mass</strong>", "<em>a</em>", "<li>Newton</li>",
                 "<table>", "<td>1</td>", 'class="language-python"', "F = m * a",
                 'href="https://canvas.yu.edu/x"', 'src="diagram1.png"', "<p class=meta>s</p>"):
        assert good in html, good


def test_the_draft_line_names_the_watermark_on_one_line():
    # Since August 2026 Claude and Gemini mark their text invisibly (EU AI Act
    # Article 50), so a draft handed in unrewritten can be traced to a model.
    # One line even with the longest date: a second line would push a
    # one-page tailored resume onto two.
    from datetime import date
    line = documents.subtitle_for(date(2026, 9, 30))
    assert line.startswith("StudyBuddy draft, 30 September 2026.")
    assert "AI watermark" in line and "your own words" in line
    pdf = documents.pdf_bytes(documents.Doc("Tailored resume", "Body."), line)
    page_text = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
    assert line in page_text.splitlines()


def test_a_pdf_sets_no_joined_letters_so_its_words_read_back_as_typed():
    # An employer's system searches a resume's text: "oﬃce" (one glyph for "ffi") is not "office" (2026-10-19).
    # The words come back as their own letters, with nothing between them.
    words = "The office's financial workflow, efficient and fluffy; a shift of staff, Effie's firefly"
    md = f"# Dana Levi\n\n## Experience\n- {words}\n- **{words}**\n\n[{words}](https://example.com)\n"
    pdf = documents.pdf_bytes(documents.Doc("Tailored resume", md), documents.subtitle_for(date(2026, 10, 19)))
    from pypdf import PdfReader
    for read in (pymupdf.open(stream=pdf, filetype="pdf")[0].get_text(),
                 PdfReader(io.BytesIO(pdf)).pages[0].extract_text()):
        assert read.count(words) == 3, read
        assert not re.search("[ﬀ-ﬆ​-‍⁠﻿]", read)
    # What the page shows is unchanged: the draft line, the heading, and no markup set as text.
    text_ = pymupdf.open(stream=pdf, filetype="pdf")[0].get_text()
    assert "StudyBuddy draft, 19 October 2026." in text_ and "Dana Levi" in text_ and "span" not in text_
    # Code is set as written, and an entity or an attribute is never split.
    md = "Use `diff -f` & <https://office.example/fi?f=1>\n\n```\nif f: off()\n```\n"
    text_ = pymupdf.open(stream=documents.pdf_bytes(documents.Doc("t", md)), filetype="pdf")[0].get_text()
    assert "diff -f" in text_ and "& " in text_ and "https://office.example/fi?f=1" in text_ and "if f: off()" in text_


@pytest.mark.skipif(shutil.which("tectonic") is None, reason="no tectonic on this machine")
def test_latex_is_compiled_as_written():
    # The rewrite's LaTeX sets its own ligatures off (resume_tex.PREAMBLE); nothing of the PDF fix reaches it.
    source = "\\documentclass{article}\\begin{document}office financial\\end{document}"
    pdf, log = documents.compile_tex(source)
    assert pdf is not None, log
    assert "<span" not in source and pdf[:5] == b"%PDF-"


FIGURE = ('```figure\n{"caption": "Figure 1", "x": {"label": "Quantity", "max": 10}, "y": {"label": "Price", "max": 10}, '
          '"lines": [{"points": [[0, 10], [10, 0]], "label": "D"}]}\n```')
PAPER = (f"# Exam 2 practice\n\n## Part A\n\n{FIGURE}\n\n**1.** Refer to Figure 1. The price is:\n\n"
         "- (a) $1\n- (b) $2\n- (c) $3\n- (d) $4\n\n**2.** From the schedule:\n\n"
         "| Quantity | 1 | 2 |\n|---|---|---|\n| Price | $10 | $9 |\n")


def test_a_mock_paper_draws_its_figures_beside_the_questions_and_keeps_its_tables():
    # Ari, 2026-11-12: a mock exam read as notes, not a paper. Its graphs are drawn where the question asks about them.
    html = documents.to_html(documents.Doc("Exam", PAPER))
    assert "```figure" not in html and "language-figure" not in html
    assert html.index('<img src="data:image/png;base64,') < html.index("Refer to Figure 1")
    assert html.count('<p class="choice') == 4 and "<li>" not in html and "<table>" in html and "<td>$10</td>" in html


def test_a_figure_that_cannot_be_drawn_stays_as_written():
    html = documents.to_html(documents.Doc("Exam", "```figure\n{not json\n```\n"))
    assert "<img" not in html and "{not json" in html


def test_word_and_pdf_carry_a_mock_papers_figure_and_table():
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("Exam", PAPER))))
    assert len(word.inline_shapes) == 1
    assert len(word.tables) == 1 and word.tables[0].cell(1, 1).text == "$10"
    pdf = pymupdf.open(stream=documents.pdf_bytes(documents.Doc("Exam", PAPER)), filetype="pdf")
    assert pdf[0].get_images() and "Refer to Figure 1" in pdf[0].get_text()
    # Its picture is kept compressed: uncompressed, one figure made the PDF 2.2 MB.
    assert len(documents.pdf_bytes(documents.Doc("Exam", PAPER))) < 400_000


def test_a_mock_papers_answer_key_starts_a_new_page_in_its_doc():
    doc = documents.compose({"kind": "mock_exam", "title": "Exam", "content": PAPER, "meta": {"answer_key": "Question 1: (b)"}})
    html = documents.to_html(doc)
    assert '<h2 style="page-break-before:always">Answer key</h2>' in html
    assert html.index("Refer to Figure 1") < html.index("Answer key") < html.index("Question 1: (b)")


def test_word_keeps_a_pipe_block_with_no_rows_as_text():
    # Codex review 2026-11-12: a lone |---|---| made max() of nothing.
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", "Before\n\n|---|---|\n\nAfter"))))
    assert not word.tables and "|---|---|" in "\n".join(p.text for p in word.paragraphs)


def test_word_keeps_an_escaped_pipe_in_its_cell():
    # Codex fifth pass, 2026-11-12: P(A | B) moved the probability out of its column.
    md = "| Event | P |\n|---|---|\n| A \\| B | 0.5 |\n"
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", md))))
    assert [c.text for c in word.tables[0].rows[1].cells] == ["A | B", "0.5"]


def test_word_keeps_a_table_too_wide_to_build_as_text():
    # Codex sixth pass, 2026-11-12: one 10,000-column header row and 10,000 short rows asked for 100 million cells.
    md = "|" + "x|" * 10000 + "\n" + "|x|\n" * 10000
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", md))))
    assert not word.tables


def test_word_keeps_absolute_value_bars_as_maths_not_a_table():
    # Codex ninth pass, 2026-11-12: any line opening with | became a table, |x| = 5 two cells.
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", "**1.** Solve:\n\n|x| = 5\n\n|A| = ad − bc\n"))))
    text = "\n".join(p.text for p in word.paragraphs)
    assert not word.tables and "|x| = 5" in text and "|A| = ad − bc" in text


@pytest.mark.parametrize("md, rows", [
    ("| Value\n| ---\n| 5\n", [["Value"], ["5"]]),                     # one column, no closing pipes
    ("A | B\n--- | ---\n1 | 2\n", [["A", "B"], ["1", "2"]]),           # no outer pipes
    ("| Sign |\n|:---:|\n| - |\n", [["Sign"], ["-"]]),                 # a dash is data; only the rule goes
])
def test_word_reads_tables_as_markdown_does(md, rows):
    # Codex tenth pass, 2026-11-12.
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", md))))
    assert [[c.text for c in r.cells] for r in word.tables[0].rows] == rows


def test_word_reads_a_long_line_under_a_pipe_in_one_pass():
    # Codex tenth pass: a regex backtracked over the spaces of the line under a header. No time is asserted.
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", "| a\n" + " " * 200000 + "x\n"))))
    assert not word.tables


@pytest.mark.parametrize("md, rows", [
    ("| A | B |\n|---|---|\n| 1 | 2 |\n3\n| 4 | 5 |\n", [["A", "B"], ["1", "2"], ["3", ""], ["4", "5"]]),
    ("| A | B |\n|---|---|\n| left\\\\| right |\n", [["A", "B"], ["left\\", "right"]]),
])
def test_word_keeps_each_row_and_cell_where_the_doc_has_it(md, rows):
    # Codex eleventh pass, 2026-11-12: a row with no pipe ended the table; \\| is a backslash, then a column.
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", md))))
    assert [[c.text for c in r.cells] for r in word.tables[0].rows] == rows


def test_word_keeps_a_pipe_inside_inline_code_in_its_cell():
    # Codex twelfth pass, 2026-11-12: `a|b` split its cell and moved 7 out of its column.
    md = "| Expression | Value |\n|---|---|\n| `a|b` | 7 |\n"
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", md))))
    assert [c.text for c in word.tables[0].rows[1].cells] == ["a|b", "7"]


def test_word_reads_an_escaped_backtick_as_a_backtick_not_code():
    # Codex thirteenth pass, 2026-11-12: \`a|b\` opened a code span and moved 7 a column left.
    md = "| Literal | Other | Value |\n|---|---|---|\n| \\`a|b\\` | 7 |\n"
    word = Document(io.BytesIO(documents.docx_bytes(documents.Doc("T", md))))
    assert [c.text for c in word.tables[0].rows[1].cells] == ["`a", "b`", "7"]


CRAFTED = {"unclosed figure fences": ("```figure\n", 200000), "scattered backticks": ("` a ", 200000),
           "unclosed tags": ("<a\n", 200000), "setext headings": ("a\n=\n", 200000),
           "short run of backticks": ("`", 3000), "short run of brackets": ("[", 10000)}


@pytest.mark.parametrize("unit, size", CRAFTED.values(), ids=CRAFTED.keys())
def test_a_crafted_draft_renders_in_bounded_time(unit, size, monkeypatch):
    # 2026-11-12: Python-Markdown is quadratic or worse in matches per block: 40 s to 207 s at 200,000 characters,
    # and 3,000 backticks would take about a minute (Codex). The child is stopped at the cap and the draft shown as
    # written. The bound is minutes, not milliseconds.
    monkeypatch.setattr(documents, "RENDER_SECONDS", 1.0)
    body = (unit * size)[:size]
    start = time.monotonic()
    page = documents.to_html(documents.Doc("T", body))
    pdf = documents.pdf_bytes(documents.Doc("T", body))
    assert time.monotonic() - start < 60
    assert "too complex to lay out" in page and pdf.startswith(b"%PDF")


def test_a_draft_renders_in_the_child_exactly_as_in_process():
    body = (NOTE_MD + "Café ☕ — 𝑥² | *em* and `code` <b>x</b>\r\n\n| A | B |\n|---|---|\n| 1 | 2 |\n\n") * 120
    assert documents._markdown(body) == documents.md.markdown(body, extensions=documents._EXTENSIONS)


def test_unclosed_mermaid_fences_are_read_in_one_pass():
    # The fence regex scanned to the end from each opener with no closer: quadratic, 14 s at 200,000 characters.
    body = "```mermaid\n" * 100000 + "```mermaid\ngraph TD\nA-->B\n```\n" + "```mermaid\n" * 100000
    start = time.monotonic()
    found = documents.mermaid_sources(body)
    assert len(found) == 1 and found[0].endswith("graph TD\nA-->B\n")
    assert documents.mermaid_sub(lambda m: "X", body).count("X") == 1
    assert time.monotonic() - start < 60


@pytest.mark.parametrize("body", ["```mermaid\na\n```\n\n```mermaid\nb\n```  \ntail", "```mermaid\na\n```",
                                  "```mermaid\nx\n```mermaid\ny\n```\n```mermaid\nz", "no fence", "```\n```mermaid\n"])
def test_the_mermaid_scan_matches_the_fence_regex(body):
    assert documents.mermaid_sources(body) == documents._MERMAID_FENCE.findall(body)
    assert documents.mermaid_sub(lambda m: f"<{m.group(1)}>", body) == \
        documents._MERMAID_FENCE.sub(lambda m: f"<{m.group(1)}>", body)


# Short ids: pytest puts the id in PYTEST_CURRENT_TEST, and Linux refuses to start the render child with one
# environment string over 128 KiB (E2BIG on every cloud shard; macOS has no such cap).
@pytest.mark.parametrize("body", ["<" * 200000, "a" * 200000], ids=["angle-brackets", "letters"])
def test_a_long_unbroken_run_is_drawn_into_a_pdf_in_bounded_time(body):
    # Codex, 2026-11-12: PyMuPDF never finished drawing 200,000 "<". No time is asserted beyond minutes.
    start = time.monotonic()
    assert documents.pdf_bytes(documents.Doc("T", body)).startswith(b"%PDF")
    assert time.monotonic() - start < 60


def test_cutting_long_runs_into_spans_leaves_the_pdf_lines_as_they_were(monkeypatch):
    body = "See https://example.com/" + "abcdefghij" * 30 + " for it.\n\n```\n" + "x" * 250 + "\n```\n\nThe office."

    def lines(pdf):
        with pymupdf.open(stream=pdf, filetype="pdf") as p:
            return [(round(ln["bbox"][1]), "".join(s["text"] for s in ln["spans"]))
                    for page in p for block in page.get_text("dict")["blocks"] for ln in block.get("lines", [])]
    cut = lines(documents.pdf_bytes(documents.Doc("T", body)))
    monkeypatch.setattr(documents, "_unrun", lambda html: html)
    assert cut == lines(documents.pdf_bytes(documents.Doc("T", body)))


def test_a_pdf_stops_at_its_page_cap_and_says_so():
    # Codex third pass, 2026-11-12: 66,666 one-letter paragraphs laid out 2,223 pages, slower page by page.
    pdf = documents.pdf_bytes(documents.Doc("T", "x\n\n" * 66666))
    with pymupdf.open(stream=pdf, filetype="pdf") as p:
        assert p.page_count == documents.PAGES + 1
        assert "runs past 300 pages" in p[-1].get_text()


def test_figures_past_the_cap_are_left_as_written():
    # Codex third pass, 2026-11-12: 2,400 figures held a request 43 s at about 18 ms each.
    fence = '```figure\n{"x": {"min": 0, "max": 4}, "y": {"min": 0, "max": 4}}\n```\n\n'
    pics = documents.pictures(fence * (documents.figures.MOST + 5), None)
    assert len(pics.images) == documents.figures.MOST and pics.markdown.count("```figure") == 5


def test_thousands_of_drawn_diagrams_are_inlined_in_one_pass():
    # Codex fourth pass, 2026-11-12: a replace per picture over the growing page took 15 s for 3,000 diagrams.
    from studybuddy_server import figures
    png = figures.png_of('{"x": {"min": 0, "max": 4}, "y": {"min": 0, "max": 4}}')
    start = time.monotonic()
    page = documents.to_html(documents.Doc("T", "```mermaid\ngraph TD;A-->B\n```\n" * 6000), render=lambda src: png)
    assert time.monotonic() - start < 60
    # Only figures.MOST of them are drawn since deepsec's cap (2026-11-21); the rest stay as written.
    assert page.count("data:image/png;base64,") == figures.MOST and 'src="diagram' not in page


MC_MD = ("**1.** Demand is inelastic. If the seller raises the price, total revenue will:\n\n"
         "- (a) rise\n- (b) fall\n- (c) stay the same\n- (d) fall to zero\n\n"
         "Notes:\n\n- Newton\n- Galileo\n")


def test_multiple_choice_prints_as_lettered_lines_without_bullets():
    """Ari, 2026-11-16: "the multiple choice format isnt nice". A list whose every item is a lettered choice prints as
    the exam would, each choice on its own indented line with no bullet; any other list stays a list."""
    html = documents.to_html(documents.Doc("Mock", MC_MD))
    assert html.count('<p class="choice') == 4 and "<li>(a)" not in html
    assert "<li>Newton</li>" in html, "a list that is not choices keeps its bullets"
    page = pymupdf.open(stream=documents.pdf_bytes(documents.Doc("Mock", MC_MD)), filetype="pdf")[0].get_text()
    lines = [ln.strip() for ln in page.splitlines()]
    assert "(a) rise" in lines and not any(ln.startswith("•") and "(a)" in ln for ln in lines)
    d = Document(io.BytesIO(documents.docx_bytes(documents.Doc("Mock", MC_MD))))
    choice = next(p for p in d.paragraphs if p.text == "(a) rise")
    assert choice.style.name == "Normal" and choice.paragraph_format.left_indent is not None
    assert next(p for p in d.paragraphs if p.text == "Newton").style.name == "List Bullet"


@pytest.mark.parametrize("pair", [("a) rise", "b) fall"), ("a. rise", "b. fall"), ("(A) rise", "(B) fall"),
                                  ("A) rise", "B) fall")])
def test_the_usual_ways_of_lettering_a_choice_are_all_choices(pair):
    html = documents.to_html(documents.Doc("Mock", f"**1.** Q:\n\n- {pair[0]}\n- {pair[1]}\n- (z) other\n"))
    assert "<li>" in html, "z is no choice letter, so this list stays a list"
    html = documents.to_html(documents.Doc("Mock", f"**1.** Q:\n\n- {pair[0]}\n* {pair[1]}\n"))
    assert html.count('<p class="choice') == 2 and "<li>" not in html


def test_choices_with_blank_lines_between_them_are_choices_too():
    md = "**1.** Q:\n\n- (a) rise\n\n- (b) fall\n\n**2.** Next:\n"
    html = documents.to_html(documents.Doc("Mock", md))
    assert html.count('<p class="choice') == 2 and "<li>" not in html
    assert html.count("12pt") == 1, "only the last choice keeps the space before the next question"
    d = Document(io.BytesIO(documents.docx_bytes(documents.Doc("Mock", md))))
    a, b = (next(p for p in d.paragraphs if p.text == t) for t in ("(a) rise", "(b) fall"))
    assert a.paragraph_format.space_after.pt == 3 and b.paragraph_format.space_after.pt == 12


def test_a_choice_carries_nothing_the_sanitizer_took_out():
    """Security review of 8a63bbf: the choice rewrite runs after nh3.clean. It only moves cleaned list items into
    <p> tags whose attributes are constants, so markup in a choice stays stripped or escaped."""
    md = ('**1.** Q:\n\n- (a) <script>alert(1)</script>x\n- (b) <img src=x onerror=alert(1)>y\n'
          '- (c) "quote" > </li></ul><p style="x">z\n- (d) <ul><li>nested</li></ul>w\n')
    html = documents.to_html(documents.Doc("Mock", md))
    assert "<script" not in html and "onerror" not in html and 'style="x"' not in html
    assert all(s in ("margin:0 0 3pt 18pt", "margin:0 0 12pt 18pt") for s in re.findall(r'style="([^"]*)"', html)
               if s != "page-break-before:always")


@pytest.mark.parametrize("md", [
    "Authors:\n\n- A. Smith\n- B. Jones\n",                      # initials, not choices
    "Bacteria:\n\n- E. coli\n- B. subtilis\n",                    # out of order
    "One:\n\n- (a) alone\n",                                      # one item is no choice list
    "Mixed:\n\n- (a) rise\n- b. fall\n",                          # two kinds of lettering
])
def test_a_list_is_choices_only_when_lettered_in_order_from_a(md):
    """Train 78 review, P2: a list of initials printed as answer choices. Both renderers now ask the same thing."""
    assert '<p class="choice' not in documents.to_html(documents.Doc("Notes", md))
    d = Document(io.BytesIO(documents.docx_bytes(documents.Doc("Notes", md))))
    items = [ln[2:] for ln in md.splitlines() if ln.startswith("- ")]
    assert all(p.style.name == "List Bullet" for p in d.paragraphs if p.text in items) and items


def test_bold_letters_are_choices_in_both_renderers_alike():
    md = "**1.** Q:\n\n- **(a)** rise\n- **(b)** fall\n\nNames:\n\n- Newton\n- A. Smith\n"
    html = documents.to_html(documents.Doc("Mock", md))
    assert html.count('<p class="choice') == 2 and "<li>Newton</li>" in html and "<li>A. Smith</li>" in html
    d = Document(io.BytesIO(documents.docx_bytes(documents.Doc("Mock", md))))
    styles = {p.text: p.style.name for p in d.paragraphs}
    assert styles["(a) rise"] == styles["(b) fall"] == "Normal"
    assert styles["Newton"] == styles["A. Smith"] == "List Bullet"
