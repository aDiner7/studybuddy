"""Mermaid fences become pictures in the PDF, the Word file and the Doc
HTML, rendered once per student and diagram; without a renderer the fence
stays as code."""
import io
import shutil
import uuid

import pymupdf
import pytest
from docx import Document
from sqlalchemy import text

from studybuddy_server import documents
from tests.server.test_documents import _student, _submission

MD = "# Map\n\nBefore.\n\n```mermaid\ngraph TD; A-->B\n```\n\nAfter.\n"
def _white_png() -> bytes:
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 4, 4), False)
    pix.clear_with(255)
    return pix.tobytes("png")


PNG = _white_png()


def _fake_renderer(calls: list):
    def render(source):
        calls.append(source)
        return PNG
    return render


def test_pictures_replace_fences_and_fall_back_without_a_renderer():
    pics = documents.pictures(MD, None)
    assert pics.images == {} and "```mermaid" in pics.markdown
    calls = []
    pics = documents.pictures(MD, _fake_renderer(calls))
    assert list(pics.images) == ["diagram1.png"] and calls == ["graph TD; A-->B\n"]
    assert '<img src="diagram1.png"' in pics.markdown and "```mermaid" not in pics.markdown
    pics = documents.pictures(MD, lambda s: None)      # a renderer that fails keeps the code
    assert "```mermaid" in pics.markdown


def test_pdf_word_and_doc_html_carry_the_picture(owner_engine, app_engine, monkeypatch):
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "notes", MD, {"chapter": "Map", "mermaid": ["flowchart LR; X-->Y"]})
    calls = []
    monkeypatch.setattr(documents.mermaid, "png_of", _fake_renderer(calls))   # no browser in the suite
    if True:
        _, pdf, _ = documents.build(app_engine, sid, sub, "pdf")
        pages = pymupdf.open(stream=pdf, filetype="pdf")
        # get_images() lists unique image objects and both diagrams are the
        # same bytes here; placements are what the reader sees.
        assert sum(len(p.get_image_info()) for p in pages) == 3, "the fence, the extra diagram and StudyBuddy's mark"
        assert "Before." in pages[0].get_text() and "Diagrams" in "".join(p.get_text() for p in pages)
        _, docx, _ = documents.build(app_engine, sid, sub, "docx")
        d = Document(io.BytesIO(docx))
        assert len(d.inline_shapes) == 2
        html = documents.to_html(documents.compose({"kind": "notes", "content": MD, "meta": {}, "title": "t"}),
                                 render=documents.DiagramCache(app_engine, sid).png)
        assert 'src="data:image/png;base64,' in html and "<pre>" not in html
        assert len(calls) == 2, "each diagram rendered once; the second build and the Doc hit the cache"


def test_the_cache_is_per_student(owner_engine, app_engine):
    a, b = _student(owner_engine), _student(owner_engine)
    calls = []
    documents.DiagramCache(app_engine, a, _fake_renderer(calls)).png("graph TD; A-->B")
    documents.DiagramCache(app_engine, a, _fake_renderer(calls)).png("graph TD; A-->B")
    documents.DiagramCache(app_engine, b, _fake_renderer(calls)).png("graph TD; A-->B")
    assert len(calls) == 2


@pytest.mark.skipif(not documents.mermaid.available(), reason="no mermaid-cli on this machine")
def test_the_real_renderer_draws_a_png():
    png = documents.mermaid.png_of("graph TD; A-->B")
    assert png and png[:8] == b"\x89PNG\r\n\x1a\n"
    w, h = documents.mermaid.png_size(png)
    assert w > 0 and h > 0


def _cache_old_style(owner_engine, sid, source, png):
    with owner_engine.begin() as c:
        c.execute(text("INSERT INTO diagram_cache (student_id, source_hash, png) VALUES (:s, :h, :p)"),
                  {"s": sid, "h": documents.source_hash(source), "p": png})


def test_a_picture_drawn_in_an_older_style_is_redrawn_once(owner_engine, app_engine):
    """The StudyBuddy theme (2026-09-28) replaces pictures cached before it,
    under the same hash, so the reader's image URL does not change."""
    sid = _student(owner_engine)
    _cache_old_style(owner_engine, sid, "graph TD; A-->B", PNG)
    calls = []
    first = documents.DiagramCache(app_engine, sid, _fake_renderer(calls)).png("graph TD; A-->B")
    again = documents.DiagramCache(app_engine, sid, _fake_renderer(calls)).png("graph TD; A-->B")
    assert len(calls) == 1 and first == again
    assert documents.mermaid.current(again)


def test_an_old_picture_is_kept_when_the_redraw_fails(owner_engine, app_engine):
    """A diagram in the old style beats "not drawn yet"."""
    sid = _student(owner_engine)
    _cache_old_style(owner_engine, sid, "graph TD; A-->B", PNG)
    assert documents.DiagramCache(app_engine, sid, lambda s: None).png("graph TD; A-->B") == PNG
    calls = []
    documents.DiagramCache(app_engine, sid, _fake_renderer(calls)).png("graph TD; A-->B")
    assert len(calls) == 1, "still stale, so the next call tries again"


def test_output_that_is_not_a_png_never_replaces_a_picture(owner_engine, app_engine):
    """Codex, 2026-09-28: bytes that are not a PNG cannot be stamped, so
    stored they would stay stale and be redrawn on every build."""
    sid = _student(owner_engine)
    _cache_old_style(owner_engine, sid, "graph TD; A-->B", PNG)
    assert documents.DiagramCache(app_engine, sid, lambda s: b"not a png").png("graph TD; A-->B") == PNG
    assert documents.DiagramCache(app_engine, sid, lambda s: b"not a png").png("graph TD; C-->D") is None
    signature_only = b"\x89PNG\r\n\x1a\n"                       # Codex pass 2: truncated output
    assert documents.DiagramCache(app_engine, sid, lambda s: signature_only).png("graph TD; A-->B") == PNG
    with owner_engine.begin() as c:
        assert bytes(c.execute(text("SELECT png FROM diagram_cache WHERE student_id = :s"), {"s": sid}).scalar()) == PNG


def test_redraw_walks_every_notes_diagram(owner_engine, app_engine, monkeypatch):
    """One pass after the deploy brings every existing chapter to the new
    style: the diagram in meta and any fence in the body."""
    from studybuddy_server import redraw
    sid = _student(owner_engine)
    _submission(app_engine, sid, "notes", MD, {"mermaid": ["flowchart LR; X-->Y"]})
    _cache_old_style(owner_engine, sid, "graph TD; A-->B", PNG)
    calls = []
    monkeypatch.setattr(documents.mermaid, "png_of", _fake_renderer(calls))
    assert redraw.student(app_engine, sid) == (2, 0)
    assert sorted(calls) == ["flowchart LR; X-->Y", "graph TD; A-->B\n"]
    assert redraw.student(app_engine, sid) == (0, 0), "a second pass finds nothing stale"


def test_redraw_counts_a_failed_render(owner_engine, app_engine, monkeypatch):
    """Codex, 2026-09-28: a missing renderer returns None, not an error, and
    a pass that drew nothing must not read as done."""
    from studybuddy_server import redraw
    sid = _student(owner_engine)
    _submission(app_engine, sid, "notes", MD)
    _cache_old_style(owner_engine, sid, "graph TD; A-->B", PNG)
    monkeypatch.setattr(documents.mermaid, "png_of", lambda s: None)
    assert redraw.student(app_engine, sid) == (0, 1)
    monkeypatch.setattr(documents.mermaid, "png_of", lambda s: b"\x89PNG")
    assert redraw.student(app_engine, sid) == (0, 1), "the cache's rule, not a looser one"
    monkeypatch.setattr(redraw, "linked_students", lambda engine: [sid])
    monkeypatch.setattr(redraw, "_engine", lambda: app_engine)
    assert redraw.main() == 1


def test_a_notes_submit_draws_its_diagrams_without_google(owner_engine, app_engine):
    """alight, 2026-09-29: on Muse with no Google Docs, every diagram said
    "not drawn yet", because only the Docs copy and a download drew one.
    The submit draws them now, for every student."""
    sid = _student(owner_engine)
    sub = _submission(app_engine, sid, "notes", MD, {"chapter": "Map", "mermaid": ["flowchart LR; X-->Y"]})
    calls = []
    assert documents.draw_notes(app_engine, sid, sub, _fake_renderer(calls)) == 2
    # Drawn from the document as composed, as a download draws them (Codex gate pass 1): the same hash.
    assert sorted(calls) == sorted(["flowchart LR; X-->Y\n", "graph TD; A-->B\n"])
    with owner_engine.connect() as c:
        hashes = set(c.execute(text("SELECT source_hash FROM diagram_cache WHERE student_id = :s"), {"s": sid}).scalars())
    assert hashes == {documents.source_hash("flowchart LR; X-->Y"), documents.source_hash("graph TD; A-->B\n")}
    draft = _submission(app_engine, sid, "draft", MD)
    assert documents.draw_notes(app_engine, sid, draft, _fake_renderer(calls)) == 0, "only notes carry diagrams"
    assert documents.draw_notes(app_engine, sid, uuid.uuid4(), _fake_renderer(calls)) == 0


def test_the_app_hands_every_submit_to_the_drawer(owner_engine, app_engine, migrated_db):
    from studybuddy_server import tools
    from studybuddy_server.app import Deps, create_app
    from tests.server.test_connector import _settings
    seen = []
    create_app(Deps(settings=_settings(migrated_db["app"]), engine=app_engine, verify=lambda code, uri: None,
                    draw=lambda eng, sid, sub: seen.append((sid, sub))))
    sid, sub = _student(owner_engine), uuid.uuid4()
    assert tools.AFTER_SUBMIT(app_engine, sid, sub) is None      # no Google: no Doc, and still drawn
    assert seen == [(sid, sub)]


def test_one_document_draws_at_most_the_figure_cap():
    """deepsec, 2026-11-21: every mermaid fence in a document was drawn, seconds of headless browser each. A
    document draws as many as a paper may (figures.MOST); the rest stay as written."""
    calls = []
    md = "".join(f"```mermaid\ngraph TD; A{i}-->B\n```\n\n" for i in range(documents.figures.MOST + 5))
    pics = documents.pictures(md, _fake_renderer(calls))
    assert len(calls) == documents.figures.MOST and len(pics.images) == documents.figures.MOST
    assert pics.markdown.count("```mermaid") == 5


def test_a_notes_submit_and_its_download_draw_the_same_capped_diagrams(owner_engine, app_engine, monkeypatch):
    """Codex gate pass 1: the drawer took the meta diagrams first and the download the body's, so one document drew
    60. Both take the first figures.MOST of the document as composed."""
    sid = _student(owner_engine)
    fences = "".join(f"```mermaid\ngraph TD; F{i}-->B\n```\n\n" for i in range(30))
    sub = _submission(app_engine, sid, "notes", fences, {"mermaid": [f"graph TD; M{i}-->B" for i in range(30)]})
    calls = []
    monkeypatch.setattr(documents.mermaid, "png_of", _fake_renderer(calls))
    assert documents.draw_notes(app_engine, sid, sub) == documents.figures.MOST
    documents.build(app_engine, sid, sub, "pdf")
    assert len(calls) == len(set(calls)) == documents.figures.MOST, "the download drew nothing the drawer had not"


def test_requests_for_one_diagram_at_once_draw_it_once(owner_engine, app_engine, monkeypatch):
    """Codex gate pass 1: the hold is set only after a render, so a burst for one broken source drew it once per
    request. A render under way is waited on, not repeated."""
    import threading
    sid = _student(owner_engine)
    calls, go = [], threading.Event()

    def slow(source):
        calls.append(source)
        go.wait(5)
        return None
    monkeypatch.setattr(documents.mermaid, "png_of", slow)
    got = []
    threads = [threading.Thread(target=lambda: got.append(documents.DiagramCache(app_engine, sid).png("graph TD; x")))
               for _ in range(4)]
    for t in threads:
        t.start()
    while not calls:
        pass
    import time
    time.sleep(0.2)
    go.set()
    for t in threads:
        t.join(10)
    assert calls == ["graph TD; x"] and got == [None] * 4


def test_a_diagram_that_failed_is_not_drawn_again_on_every_request(owner_engine, app_engine, monkeypatch):
    """deepsec, 2026-11-21: a source the renderer cannot draw was drawn again on every download. A failure is held
    for a while, so a broken diagram costs one render, and tried again after it, since a renderer can fail for a
    moment (a hung browser) as well as for good."""
    sid = _student(owner_engine)
    calls = []
    monkeypatch.setattr(documents.mermaid, "png_of", lambda s: calls.append(s))      # draws nothing
    for _ in range(3):
        assert documents.DiagramCache(app_engine, sid).png("graph TD; broken") is None
    assert calls == ["graph TD; broken"]
    monkeypatch.setattr(documents.mermaid, "png_of", _fake_renderer(calls))
    assert documents.DiagramCache(app_engine, sid).png("graph TD; other") is not None, "only that source is held"
    assert documents.DiagramCache(app_engine, sid).png("graph TD; broken") is None and len(calls) == 2
    now = documents._clock()
    monkeypatch.setattr(documents, "_clock", lambda: now + documents.FAILED_FOR + 1)
    assert documents.DiagramCache(app_engine, sid).png("graph TD; broken") is not None and len(calls) == 3


def test_a_diagram_waited_on_gets_the_picture_however_long_its_drawing_takes(owner_engine, app_engine, monkeypatch):
    """Codex gate pass 2: a request waiting on another's render gave up after TIMEOUT + 30 s, though the render may
    wait TIMEOUT for a browser and take TIMEOUT more, and its download kept the fence as code for good. It waits for
    the render, whose every step is bounded. TIMEOUT is set so that the old wait was 0.2 s."""
    import threading
    import time
    sid = _student(owner_engine)
    monkeypatch.setattr(documents.mermaid, "TIMEOUT", -29.8)
    started = threading.Event()

    def slow(source):
        started.set()
        time.sleep(0.6)
        return PNG
    monkeypatch.setattr(documents.mermaid, "png_of", slow)
    got = {}
    leader = threading.Thread(target=lambda: got.setdefault("leader", documents.DiagramCache(app_engine, sid).png("graph TD; y")))
    leader.start()
    started.wait(5)
    got["follower"] = documents.DiagramCache(app_engine, sid).png("graph TD; y")
    leader.join(5)
    assert got["follower"] is not None and got["follower"] == got["leader"]
